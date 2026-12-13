"""Crash harness: drive a job + action record to an injection point, die hard.

Run as: python -m tests.resilience.crash_harness <db> <step>

Steps: job_claim | worker_start | mid_worker | post_worker
The last printed stdout line is JSON with the job id, action id and any
worker child pids, so the parent test can verify what survived.
"""

from __future__ import annotations

import json
import os
import sys
import threading
import time
from pathlib import Path

import psutil


def _die(step: str, job_id: str, action_id: str, worker_pids: list[int]) -> None:
    print(
        json.dumps(
            {
                "step": step,
                "job_id": job_id,
                "action_id": action_id,
                "worker_pids": worker_pids,
            }
        ),
        flush=True,
    )
    os._exit(42)  # hard death: no finally, no checkpoint, job handle left to the kernel


def _wait_for_children(timeout_s: float = 15.0) -> list[psutil.Process]:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        children = psutil.Process().children(recursive=True)
        if children:
            return children
        time.sleep(0.05)
    raise RuntimeError("worker process never appeared")


def main() -> None:
    db = Path(sys.argv[1])
    step = sys.argv[2]

    from orion.domain.action import ActionIntent, ActionRecord, args_hash
    from orion.domain.models import DomainEvent, Limits
    from orion.infrastructure.persistence.sqlite.scheduled_jobs import SqliteScheduler
    from orion.infrastructure.persistence.sqlite.uow import UnitOfWork
    from orion.infrastructure.workers.runner import ProcessWorker
    from orion.shared.enums import SourceLabel

    created_at = "2026-12-13T00:00:00Z"
    scheduler = SqliteScheduler(db)
    job = scheduler.schedule(
        "run_capability",
        run_at=time.time() - 1,
        payload={"entrypoint": "slow_worker:main", "args": {"seconds": 30}},
    )
    assert scheduler.due(time.time()), "job not claimed"

    record = ActionRecord(
        task_id="tsk_crash",
        intent=ActionIntent(
            capability_id="workspace.inspect",
            capability_version="1.0.0",
            args_hash=args_hash({"path": "."}),
            args_redacted={"path": "."},
            target=str(Path.cwd()),
            precondition=None,
            limits={"timeout_ms": 60000},
            job_id=job.id,
        ),
        created_at=created_at,
        updated_at=created_at,
    )
    with UnitOfWork(db) as uow, uow.transaction():
        uow.write_action(record)
        uow.write_events(
            [
                DomainEvent(
                    aggregate_type="action",
                    aggregate_id=record.id,
                    event_type="ActionIntended",
                    source=SourceLabel.HOST,
                    created_at=created_at,
                )
            ]
        )

    if step == "job_claim":
        _die(step, job.id, record.id, [])

    record.mark_dispatched()
    with UnitOfWork(db) as uow, uow.transaction():
        uow.write_action(record)
        uow.write_events(
            [
                DomainEvent(
                    aggregate_type="action",
                    aggregate_id=record.id,
                    event_type="ActionDispatched",
                    source=SourceLabel.HOST,
                    created_at=created_at,
                )
            ]
        )

    if step in ("worker_start", "mid_worker"):
        worker = ProcessWorker(Limits(timeout_ms=60_000), module_root="tests.fakes")
        thread = threading.Thread(
            target=worker.run, args=("slow_worker:main", {"seconds": 30}), daemon=True
        )
        thread.start()
        children = _wait_for_children()
        if step == "mid_worker":
            time.sleep(1.0)
        _die(step, job.id, record.id, [p.pid for p in children])

    if step == "post_worker":
        # Worker finished, but no outcome was recorded yet.
        worker = ProcessWorker(Limits(timeout_ms=60_000), module_root="tests.fakes")
        result = worker.run("slow_worker:main", {"seconds": 0})
        assert result.success
        _die(step, job.id, record.id, [])

    raise SystemExit(f"unknown step {step!r}")


if __name__ == "__main__":
    main()
