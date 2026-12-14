#!/usr/bin/env python3
"""Phase 3 demo steps 1-4, host-checked, as a reproducible transcript.

1. launch/connect  : resident runtime starts; client handshake + SQLite version check
2. user intent     : intent text submitted over the pipe
3. plan persisted  : Objective + JobBrief + Task + verifier binding persisted
4. capability call : workspace.inspect dispatched through the gateway, with
                     intended / dispatched / succeeded each visible in Activity

Writes phase3/results/demo-steps-1-4.json.

    python scripts/phase3_demo.py
"""

from __future__ import annotations

import json
import threading
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "phase3" / "results" / "demo-steps-1-4.json"


def main() -> int:
    from orion.config import OrionConfig
    from orion.infrastructure.ipc.session import open_session
    from orion.infrastructure.persistence.sqlite.migrations import migrate
    from orion.infrastructure.persistence.sqlite.uow import UnitOfWork
    from orion.resident.runtime import ResidentRuntime

    workdir = ROOT / "phase3" / "results" / "demo-workdir"
    workdir.mkdir(parents=True, exist_ok=True)
    db = workdir / "orion.db"
    for suffix in ("", "-wal", "-shm"):  # fresh transcript every run
        (workdir / f"orion.db{suffix}").unlink(missing_ok=True)
    (workdir / "stop-state.json").unlink(missing_ok=True)
    migrate(db)
    pipe_name = f"orion-demo-{uuid.uuid4().hex[:8]}"
    runtime = ResidentRuntime(OrionConfig(), db, workdir / "stop-state.json", pipe_name=pipe_name)
    thread = threading.Thread(target=runtime.run, daemon=True)
    thread.start()

    transcript: dict[str, Any] = {
        "recorded_at": datetime.now(UTC).isoformat(),
        "steps": {},
        "host_checks": {},
    }
    ok = True
    try:
        deadline = time.monotonic() + 20
        while True:
            try:
                client = open_session(pipe_name, timeout_s=0.5)
                break
            except Exception:
                if time.monotonic() > deadline:
                    raise
        with client:
            # Step 1: launch/connect with handshake + SQLite version check.
            client.send({"op": "status"})
            status = client.recv()
            transcript["steps"]["1_launch_connect"] = {
                "pipe": pipe_name,
                "handshake": "mutual nonce/HMAC ok",
                "sqlite_version": status["sqlite_version"],
                "schema_version": status["schema_version"],
                "pid": status["pid"],
            }
            ok &= bool(status["ok"])

            # Step 2: user intent.
            intent = "Inspect the Orion package and report its files"
            transcript["steps"]["2_user_intent"] = {"intent": intent}

            # Steps 3+4: plan persisted and capability dispatched.
            client.send(
                {
                    "op": "objective_start",
                    "intent": intent,
                    "workspace": str(ROOT / "src" / "orion"),
                }
            )
            outcome = client.recv()
            transcript["steps"]["3_and_4_objective"] = outcome
            ok &= bool(outcome.get("ok") and outcome.get("passed"))

            client.send({"op": "events", "seq": 0, "limit": 500})
            events = client.recv()["events"]

        transcript["host_checks"] = {
            "objective_created": any(e["event_type"] == "ObjectiveCreated" for e in events),
            "plan_created": any(e["event_type"] == "PlanCreated" for e in events),
            "job_brief_posted": any(e["event_type"] == "JobBriefPosted" for e in events),
            "task_transitions": [
                e["payload"].get("new_state")
                for e in events
                if e["event_type"] == "TaskStateChanged"
            ],
            "action_statuses_in_activity": [
                e["payload"].get("status") for e in events if e["event_type"] == "ActionRecorded"
            ],
            "verification_reported": any(e["event_type"] == "VerificationReported" for e in events),
        }
        with UnitOfWork(db) as uow:
            record = uow.read_action(outcome["action_id"]) if outcome.get("action_id") else None
        transcript["host_checks"]["action_record_status"] = (
            record.status.value if record is not None else None
        )
        ok &= transcript["host_checks"]["action_statuses_in_activity"] == [
            "intended",
            "dispatched",
            "succeeded",
        ]
    finally:
        try:
            with open_session(pipe_name, timeout_s=2.0) as client:
                client.send({"op": "shutdown"})
                client.recv()
        except Exception:
            pass
        thread.join(timeout=10)
    transcript["passed"] = bool(ok)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(transcript, indent=2), encoding="utf-8")
    print(json.dumps(transcript, indent=2))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
