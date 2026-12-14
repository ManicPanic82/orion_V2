"""Kill injection at each action step: recovery via reconcile + WAL integrity.

The crash harness (tests/resilience/crash_harness.py) drives a real job and a
persisted action record to one injection point and dies via os._exit:

- job_claim   : job claimed (running), action INTENDED persisted
- worker_start: action DISPATCHED persisted, worker process spawned
- mid_worker  : worker running for >= 1 s
- post_worker : worker finished, no outcome recorded

For each step this test asserts: committed events survive; the Job Object
killed the orphaned worker; the scheduler recovers the job; the runtime marks
DISPATCHED actions UNKNOWN; reconciliation resolves the UNKNOWN via the real
use case; and the database passes WAL checkpoint + integrity_check.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import psutil
import pytest

from orion.application.use_cases.reconcile import reconcile_record
from orion.capabilities.workspace_inspect import WorkspaceInspect
from orion.config import OrionConfig
from orion.infrastructure.persistence.sqlite.connection import connect_wal, integrity_check
from orion.infrastructure.persistence.sqlite.event_journal import EventJournal
from orion.infrastructure.persistence.sqlite.migrations import migrate
from orion.infrastructure.persistence.sqlite.uow import UnitOfWork
from orion.resident.runtime import ResidentRuntime
from orion.shared.enums import ActionStatus

pytestmark = pytest.mark.resilience

ROOT = Path(__file__).resolve().parents[2]
STEPS = ["job_claim", "worker_start", "mid_worker", "post_worker"]


def _wait_dead(pid: int, since: float, timeout_s: float = 15.0) -> None:
    """Wait for a pid to die; a pid created after ``since`` is a reuse, not ours."""
    try:
        process = psutil.Process(pid)
    except psutil.NoSuchProcess:
        return
    if process.create_time() > since:
        return  # the original process died and Windows reused the pid
    process.wait(timeout=timeout_s)  # raises TimeoutExpired if it survived


@pytest.mark.parametrize("step", STEPS)
def test_kill_at_each_step_loses_nothing(tmp_path: Path, step: str) -> None:
    started_at = time.time()
    db = tmp_path / f"crash-{step}.db"
    migrate(db)
    env = dict(os.environ)
    env["PYTHONPATH"] = str(ROOT / "src")
    child = subprocess.run(
        [sys.executable, "-m", "tests.resilience.crash_harness", str(db), step],
        capture_output=True,
        text=True,
        cwd=ROOT,
        env=env,
        timeout=180,
    )
    assert child.returncode == 42, child.stderr
    payload = json.loads(child.stdout.strip().splitlines()[-1])

    # 1. Committed events survived the hard death.
    journal = EventJournal(db)
    event_types = [e["event_type"] for e in journal.since(0)]
    assert event_types[0] == "ActionIntended"
    if step != "job_claim":
        assert "ActionDispatched" in event_types

    # 2. Job-Object kill-on-close took the orphaned worker with it.
    for pid in payload["worker_pids"]:
        _wait_dead(pid, since=started_at)

    # 3. Restart recovery: scheduler + actions.
    runtime = ResidentRuntime(
        OrionConfig(), db, tmp_path / "stop-state.json", pipe_name="unused-in-this-test"
    )
    unknown = runtime.recover_actions()
    recovered_jobs = runtime.scheduler.recover_interrupted()
    assert recovered_jobs == [payload["job_id"]]
    job = runtime.scheduler.get(payload["job_id"])
    assert job.status == "pending"
    assert job.attempts == 1

    with UnitOfWork(db) as uow, uow.transaction():
        record = uow.read_action(payload["action_id"])
        assert record is not None
        if step == "job_claim":
            assert unknown == []
            assert record.status == ActionStatus.INTENDED
        else:
            assert unknown == [payload["action_id"]]
            assert record.status == ActionStatus.UNKNOWN

        # 4. Reconciliation resolves the UNKNOWN via the real use case.
        if record.status == ActionStatus.UNKNOWN:
            reconciled, method = reconcile_record(record, WorkspaceInspect().spec)
            assert method == "reobserve"
            assert reconciled.status == ActionStatus.SUCCEEDED
            uow.write_action(reconciled)
        else:
            reconciled = record

    # 5. WAL checkpoint/reset + integrity check on the recovered database.
    conn = connect_wal(db)
    try:
        busy, _log, _checkpointed = conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
        assert busy == 0
        assert integrity_check(conn) == "ok"
    finally:
        conn.close()

    # The reconciled outcome is durable.
    with UnitOfWork(db) as uow:
        final = uow.read_action(payload["action_id"])
    assert final is not None
    assert final.status == reconciled.status
