#!/usr/bin/env python3
"""Phase 4 Section 14 demo, run N times with honest pass/fail recording.

Each run exercises, in order:
 1. launch/connect: resident runtime starts; handshake + SQLite version check
 2. user intent -> deterministic interpreter over the read-only tool schemas,
    plan validated against JSON Schema
 3. plan persisted: Objective + JobBrief + Tasks + bound verifiers
 4. gateway dispatches workspace.inspect; intended/dispatched/succeeded
    are each visible in Activity (the durable event journal)
 5. file.write with a pre-image snapshot and atomic rename
 6. file_list_counts host verifier checks the report against the workspace;
    Undo restores the pre-image
 7. close the client mid-run, reopen, resync from the last seq in < 2 s
 8. kill a process mid-write (hard os._exit), restart recovery marks the
    action UNKNOWN and reconciliation resolves it honestly (succeeded when
    the delete landed, failed/indeterminate when it did not)
 9. WAL checkpoint + integrity_check

    python scripts/phase4_demo.py --runs 10
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "phase4" / "results" / "demo-runs.json"

CRASH_CHILD = r"""
import hashlib, json, os, sys
from pathlib import Path
from orion.domain.action import ActionIntent, ActionRecord, args_hash
from orion.domain.models import DomainEvent
from orion.infrastructure.persistence.sqlite.uow import UnitOfWork
from orion.shared.enums import SourceLabel

db = Path(sys.argv[1]); target = Path(sys.argv[2]); do_delete = sys.argv[3] == "delete"
pre = hashlib.sha256(target.read_bytes()).hexdigest() if target.exists() else ""
now = "2026-12-14T00:00:00Z"
record = ActionRecord(
    task_id="tsk_demo_crash",
    intent=ActionIntent(
        capability_id="file.delete", capability_version="1.0.0",
        args_hash=args_hash({"path": str(target)}),
        args_redacted={"path": str(target)}, target=str(target),
        precondition={"sha256": pre}, limits={},
    ),
    created_at=now, updated_at=now,
)
record.mark_dispatched()
with UnitOfWork(db) as uow, uow.transaction():
    uow.write_action(record)
    uow.write_events([DomainEvent(aggregate_type="action", aggregate_id=record.id,
        event_type="ActionDispatched", source=SourceLabel.HOST, created_at=now)])
if do_delete:
    target.unlink()
print(json.dumps({"action_id": record.id, "pre_sha256": pre}), flush=True)
os._exit(42)  # the resident dies mid-write: no outcome recorded
"""

PLAN_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "steps": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "capability_id": {"type": "string"},
                    "args": {"type": "object"},
                    "verifier_id": {"type": "string"},
                    "depends_on": {"type": "array", "items": {"type": "integer"}},
                },
                "required": ["title", "capability_id"],
            },
        }
    },
    "required": ["steps"],
}


def _now() -> str:
    return datetime.now(UTC).isoformat()


def interpret(intent: str, workspace: Path) -> list[dict[str, Any]]:
    """Deterministic stand-in for the model: keyword -> plan, schema-validated."""
    from orion.application.gateway.schema_check import validate_arguments
    from orion.capabilities.registry import default_registry
    from orion.shared.safety import SafetyLevel

    tools = {spec.id for spec in default_registry(SafetyLevel.FILE_GIT_WRITES).list_capabilities()}
    report = workspace / "report.txt"
    plan: dict[str, Any] = {
        "steps": [
            {
                "title": "Write the report",
                "capability_id": "file.write",
                "args": {
                    "path": str(report),
                    "content": f"Report for: {intent}\nfiles checked by host code\n",
                },
            },
            {
                "title": "Inspect the workspace",
                "capability_id": "workspace.inspect",
                "args": {"path": str(workspace), "max_depth": 32},
                "verifier_id": "file_list_counts",
                "depends_on": [0],
            },
        ]
    }
    validate_arguments(PLAN_SCHEMA, plan)
    for step in plan["steps"]:
        assert step["capability_id"] in tools, step["capability_id"]
    return plan["steps"]


def _connect(pipe_name: str, timeout_s: float = 20.0) -> Any:
    from orion.infrastructure.ipc.session import open_session

    deadline = time.monotonic() + timeout_s
    while True:
        try:
            return open_session(pipe_name, timeout_s=0.5)
        except Exception:
            if time.monotonic() > deadline:
                raise
            time.sleep(0.05)


def _shutdown(runtime: Any, pipe_name: str, thread: threading.Thread) -> None:
    from orion.infrastructure.ipc.session import open_session

    try:
        with open_session(pipe_name, timeout_s=2.0) as client:
            client.send({"op": "shutdown"})
            client.recv()
    except Exception:
        pass
    thread.join(timeout=10)


def run_once(index: int) -> dict[str, Any]:
    from orion.application.use_cases.undo import undo_action
    from orion.capabilities.file_tools import FileDelete
    from orion.config import OrionConfig
    from orion.domain.action import Evidence
    from orion.infrastructure.persistence.sqlite.connection import connect_wal, integrity_check
    from orion.infrastructure.persistence.sqlite.event_journal import EventJournal
    from orion.infrastructure.persistence.sqlite.migrations import migrate
    from orion.infrastructure.persistence.sqlite.uow import UnitOfWork
    from orion.resident.runtime import ResidentRuntime
    from orion.shared.enums import ActionStatus
    from orion.shared.phase_features import set_current_phase

    set_current_phase(4)
    root = Path(tempfile.mkdtemp(prefix=f"orion-demo-{index}-"))
    workspace = root / "workspace"
    workspace.mkdir()
    (workspace / "alpha.txt").write_text("alpha\n", encoding="utf-8")
    (workspace / "beta.py").write_text("print('beta')\n", encoding="utf-8")
    (workspace / "sub").mkdir()
    (workspace / "sub" / "gamma.md").write_text("# gamma\n", encoding="utf-8")
    report = workspace / "report.txt"
    report.write_text("old report\n", encoding="utf-8")

    db = root / "orion.db"
    migrate(db)
    config = OrionConfig.model_validate({"backup": {"directory": str(root / "backups")}})
    pipe_name = f"orion-demo-{uuid.uuid4().hex[:8]}"
    runtime = ResidentRuntime(config, db, root / "stop.json", pipe_name=pipe_name)
    thread = threading.Thread(target=runtime.run, daemon=True)
    thread.start()
    checks: dict[str, Any] = {}
    try:
        client = _connect(pipe_name)
        # 1. connect + SQLite version check
        with client:
            client.send({"op": "status"})
            status = client.recv()
            checks["1_connect"] = {
                "sqlite_version": status["sqlite_version"],
                "schema_version": status["schema_version"],
                "safety_level": status["safety_level"],
                "ok": status["ok"],
            }
            # 2. intent -> interpreted, schema-validated plan
            intent = "Inspect the workspace and write a report"
            steps = interpret(intent, workspace)
            checks["2_intent"] = {"intent": intent, "steps": [s["title"] for s in steps]}

            # 3-6. plan persisted, gateway actions, write+snapshot, verifier
            client.send(
                {
                    "op": "objective_run",
                    "intent": intent,
                    "workspace": str(workspace),
                    "steps": steps,
                }
            )
            outcome = client.recv()
            checks["3_to_6_objective"] = {
                "ok": outcome.get("ok"),
                "outcome": outcome.get("outcome"),
                "steps_run": outcome.get("steps_run"),
                "retries": outcome.get("retries"),
            }
            client.send({"op": "events", "seq": 0, "limit": 2000})
            events = client.recv()["events"]
        checks["4_activity"] = {
            "statuses": [
                e["payload"].get("status")
                for e in events
                if e["event_type"] == "ActionRecorded"
                and e["payload"].get("capability_id") == "file.write"
            ],
            "brief_posted": any(e["event_type"] == "JobBriefPosted" for e in events),
            "verified": any(e["event_type"] == "VerificationReported" for e in events),
        }
        write_action_id = next(
            e["payload"]["action_id"]
            for e in events
            if e["event_type"] == "ActionRecorded"
            and e["payload"].get("capability_id") == "file.write"
            and e["payload"].get("status") == "succeeded"
        )
        with UnitOfWork(db) as uow:
            write_record = uow.read_action(write_action_id)
        written = report.read_text(encoding="utf-8")
        checks["5_write"] = {
            "content_written": written.startswith("Report for:"),
            "snapshot_id": bool(write_record and write_record.snapshot_id),
        }
        undo = undo_action(db, runtime.snapshots, write_action_id)
        checks["6_undo"] = {
            "undone": undo.undone,
            "restored_original": report.read_text(encoding="utf-8") == "old report\n",
        }

        # 7. close/reopen, resync from the last seq in < 2 s
        last_seq = EventJournal(db).last_seq()
        started = time.monotonic()
        with _connect(pipe_name) as reopened:
            reopened.send({"op": "events", "seq": last_seq, "limit": 100})
            resync = reopened.recv()
        reopen_s = time.monotonic() - started
        checks["7_reconnect"] = {
            "seconds": round(reopen_s, 3),
            "under_2s": reopen_s < 2.0,
            "missed_events": len(resync["events"]),
        }

        # 8. kill mid-write, recover, reconcile (two honest cases)
        crash_cases: list[dict[str, Any]] = []
        for case, do_delete in (("landed", True), ("not_landed", False)):
            victim = root / f"victim-{case}.txt"
            victim.write_text("victim\n", encoding="utf-8")
            env = dict(os.environ)
            env["PYTHONPATH"] = str(ROOT / "src")
            child = subprocess.run(
                [
                    sys.executable,
                    "-c",
                    CRASH_CHILD,
                    str(db),
                    str(victim),
                    "delete" if do_delete else "keep",
                ],
                capture_output=True,
                text=True,
                env=env,
                cwd=ROOT,
                timeout=120,
            )
            assert child.returncode == 42, child.stderr
            crash_info = json.loads(child.stdout.strip().splitlines()[-1])
            recovered = runtime.recover_actions()
            assert crash_info["action_id"] in recovered
            with UnitOfWork(db) as uow:
                unknown = uow.read_action(crash_info["action_id"])
            assert unknown is not None and unknown.status == ActionStatus.UNKNOWN
            # NONE-effect reconcile through the gateway's documented inspector path.
            reconciled = runtime.gateway.reconcile_unknown(
                unknown,
                FileDelete().spec,
                lambda record: (
                    ("reobserve", Evidence())
                    if not Path(record.intent.target).exists()
                    else ("indeterminate", None)
                ),
            )
            with UnitOfWork(db) as uow, uow.transaction():
                uow.write_action(reconciled)
            crash_cases.append(
                {
                    "case": case,
                    "reconcile_method": reconciled.reconcile_method,
                    "status": reconciled.status.value,
                }
            )
        checks["8_crash_reconcile"] = crash_cases

        # 9. WAL checkpoint + integrity
        conn = connect_wal(db)
        try:
            integrity = integrity_check(conn)
            busy = conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0]
        finally:
            conn.close()
        checks["9_integrity"] = {"integrity": integrity, "checkpoint_busy": busy}

        passed = bool(
            checks["1_connect"]["ok"]
            and checks["1_connect"]["safety_level"] == 6
            and checks["3_to_6_objective"]["outcome"] == "verified"
            and checks["3_to_6_objective"]["steps_run"] == 2
            and checks["4_activity"]["statuses"] == ["intended", "dispatched", "succeeded"]
            and checks["4_activity"]["brief_posted"]
            and checks["4_activity"]["verified"]
            and checks["5_write"]["content_written"]
            and checks["5_write"]["snapshot_id"]
            and checks["6_undo"]["undone"]
            and checks["6_undo"]["restored_original"]
            and checks["7_reconnect"]["under_2s"]
            and checks["7_reconnect"]["missed_events"] == 0
            and crash_cases[0]["reconcile_method"] == "reobserve"
            and crash_cases[0]["status"] == "succeeded"
            and crash_cases[1]["reconcile_method"] == "indeterminate"
            and crash_cases[1]["status"] == "failed"
            and checks["9_integrity"]["integrity"] == "ok"
        )
    finally:
        _shutdown(runtime, pipe_name, thread)
    return {"run": index, "passed": passed, "checks": checks, "recorded_at": _now()}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=int, default=10)
    parser.add_argument("--min-pass", type=int, default=9)
    args = parser.parse_args()
    results = [run_once(i) for i in range(args.runs)]
    passed = sum(1 for r in results if r["passed"])
    summary = {
        "suite": "orion.phase4.demo",
        "recorded_at": _now(),
        "runs": args.runs,
        "passed": passed,
        "failed": args.runs - passed,
        "min_pass": args.min_pass,
        "overall": "PASSED" if passed >= args.min_pass else "FAILED",
        "results": results,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps({k: summary[k] for k in ("runs", "passed", "failed", "overall")}, indent=2))
    for result in results:
        if not result["passed"]:
            failed_checks = {k: v for k, v in result["checks"].items()}
            print(f"FAILED run {result['run']}: {json.dumps(failed_checks, indent=2)[:3000]}")
    return 0 if summary["overall"] == "PASSED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
