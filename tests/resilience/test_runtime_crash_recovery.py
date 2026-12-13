"""Crash resilience: a hard process death mid-job loses nothing.

A child process commits an event, schedules a job and claims it (status
running), then dies with os._exit (no cleanup, no WAL checkpoint). On
"restart" the committed event is still readable, the job is recovered to
pending with attempts+1, and the database passes WAL checkpoint + integrity
check.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from orion.infrastructure.persistence.sqlite.connection import connect_wal, integrity_check
from orion.infrastructure.persistence.sqlite.event_journal import EventJournal
from orion.infrastructure.persistence.sqlite.migrations import migrate
from orion.infrastructure.persistence.sqlite.scheduled_jobs import (
    PENDING,
    RUNNING,
    SqliteScheduler,
)

pytestmark = pytest.mark.resilience

CHILD = """
import os, sys, time
from pathlib import Path
from orion.domain.models import DomainEvent
from orion.infrastructure.persistence.sqlite.event_journal import append_event
from orion.infrastructure.persistence.sqlite.scheduled_jobs import SqliteScheduler
from orion.shared.enums import SourceLabel

db = Path(sys.argv[1])
scheduler = SqliteScheduler(db)
job = scheduler.schedule("run_capability", run_at=time.time() - 1)
assert scheduler.due(time.time()), "no job claimed"
append_event(db, DomainEvent(
    aggregate_type="job", aggregate_id=job.id, event_type="JobClaimed",
    payload={"job_id": job.id}, source=SourceLabel.HOST,
    created_at="2026-12-13T00:00:00Z",
))
print(job.id, flush=True)
os._exit(1)  # hard death: no finally, no checkpoint, WAL left behind
"""


def test_crash_mid_job_loses_nothing(tmp_path: Path) -> None:
    db = tmp_path / "crash.db"
    migrate(db)
    env = dict(os.environ)
    env["PYTHONPATH"] = str(Path(__file__).resolve().parents[2] / "src")
    child = subprocess.run(
        [sys.executable, "-c", CHILD, str(db)],
        capture_output=True,
        text=True,
        env=env,
        timeout=120,
    )
    assert child.returncode == 1, child.stderr
    job_id = child.stdout.strip().splitlines()[-1]

    # The committed event survived the crash.
    journal = EventJournal(db)
    events = journal.since(0)
    assert [e["event_type"] for e in events] == ["JobClaimed"]

    # The claimed job is still 'running' until recovery runs.
    scheduler = SqliteScheduler(db)
    assert scheduler.get(job_id).status == RUNNING

    # "Restart": recovery returns it to the queue, nothing lost.
    assert scheduler.recover_interrupted() == [job_id]
    recovered = scheduler.get(job_id)
    assert recovered.status == PENDING
    assert recovered.attempts == 1

    # WAL checkpoint/reset + integrity check on the post-crash database.
    conn = connect_wal(db)
    try:
        busy, _log, _checkpointed = conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
        assert busy == 0
        assert integrity_check(conn) == "ok"
    finally:
        conn.close()

    # And the recovered job is claimable again.
    assert [j.id for j in scheduler.due(__import__("time").time())] == [job_id]
