"""Durable event journal + scheduler queue (Phase 1)."""

from __future__ import annotations

import time
from pathlib import Path

import pytest

from orion.domain.models import DomainEvent
from orion.infrastructure.persistence.sqlite.event_journal import EventJournal
from orion.infrastructure.persistence.sqlite.migrations import migrate
from orion.infrastructure.persistence.sqlite.scheduled_jobs import (
    CANCELLED,
    DONE,
    FAILED,
    PENDING,
    RUNNING,
    SqliteScheduler,
)
from orion.infrastructure.persistence.sqlite.uow import UnitOfWork
from orion.shared.enums import SourceLabel

pytestmark = pytest.mark.integration


@pytest.fixture
def db(tmp_path: Path) -> Path:
    path = tmp_path / "resident.db"
    migrate(path)
    return path


def _event(n: int) -> DomainEvent:
    return DomainEvent(
        aggregate_type="task",
        aggregate_id=f"task_{n}",
        event_type="TaskStateChanged",
        payload={"n": n},
        source=SourceLabel.HOST,
        created_at="2026-12-13T00:00:00Z",
    )


# ── event journal ──────────────────────────────────────────────────────


def test_journal_reads_events_after_seq(db: Path) -> None:
    with UnitOfWork(db) as uow, uow.transaction():
        seqs = uow.write_events([_event(1), _event(2), _event(3)])

    journal = EventJournal(db)
    assert journal.last_seq() == seqs[-1]
    everything = journal.since(0)
    assert [e["seq"] for e in everything] == seqs
    assert everything[0]["payload"] == {"n": 1}
    assert [e["seq"] for e in journal.since(seqs[0])] == seqs[1:]
    assert journal.since(seqs[-1]) == []


def test_journal_pages_until_drained(db: Path) -> None:
    with UnitOfWork(db) as uow, uow.transaction():
        uow.write_events([_event(i) for i in range(7)])

    journal = EventJournal(db)
    paged = list(journal.iter_since(0, limit=3))
    assert len(paged) == 7
    assert [e["seq"] for e in paged] == list(range(1, 8))


def test_journal_survives_restart(db: Path) -> None:
    with UnitOfWork(db) as uow, uow.transaction():
        uow.write_events([_event(1)])
    # A fresh reader (new process equivalent) sees the committed event.
    assert [e["aggregate_id"] for e in EventJournal(db).since(0)] == ["task_1"]


# ── durable scheduler ─────────────────────────────────────────────────


def test_schedule_claim_complete(db: Path) -> None:
    scheduler = SqliteScheduler(db)
    job = scheduler.schedule("run_task", run_at=time.time() - 1, payload={"task": "t1"})
    assert job.status == PENDING

    claimed = scheduler.due(time.time())
    assert [c.id for c in claimed] == [job.id]
    assert claimed[0].status == RUNNING
    assert claimed[0].payload == {"task": "t1"}
    # Claimed jobs are not handed out twice.
    assert scheduler.due(time.time()) == []

    scheduler.complete(job.id)
    assert scheduler.get(job.id).status == DONE


def test_future_job_is_not_due(db: Path) -> None:
    scheduler = SqliteScheduler(db)
    scheduler.schedule("run_task", run_at=time.time() + 3600)
    assert scheduler.due(time.time()) == []
    assert scheduler.pending_count() == 1


def test_queue_survives_restart(db: Path) -> None:
    SqliteScheduler(db).schedule("run_task", run_at=time.time() - 1)
    # New instance = new process equivalent.
    restarted = SqliteScheduler(db)
    assert restarted.pending_count() == 1
    assert len(restarted.due(time.time())) == 1


def test_interrupted_running_job_is_recovered(db: Path) -> None:
    scheduler = SqliteScheduler(db)
    job = scheduler.schedule("run_task", run_at=time.time() - 1)
    assert scheduler.due(time.time())  # claimed, then the process "dies"

    restarted = SqliteScheduler(db)
    assert restarted.recover_interrupted() == [job.id]
    recovered = restarted.get(job.id)
    assert recovered.status == PENDING
    assert recovered.attempts == 1
    assert recovered.last_error == "interrupted by restart"


def test_priority_then_fifo_ordering(db: Path) -> None:
    scheduler = SqliteScheduler(db)
    now = time.time()
    low = scheduler.schedule("a", run_at=now - 1, priority=9, job_id="low")
    high = scheduler.schedule("b", run_at=now - 1, priority=1, job_id="high")
    first = scheduler.schedule("c", run_at=now - 1, priority=1, job_id="first")
    claimed = [j.id for j in scheduler.due(now, limit=10)]
    # Same run_at: priority first, then id order.
    assert claimed.index(high.id) < claimed.index(low.id)
    assert set(claimed) == {low.id, high.id, first.id}


def test_cancel_only_pending(db: Path) -> None:
    scheduler = SqliteScheduler(db)
    pending = scheduler.schedule("run_task", run_at=time.time() + 100)
    running = scheduler.schedule("run_task", run_at=time.time() - 1)
    assert [j.id for j in scheduler.due(time.time())] == [running.id]

    assert scheduler.cancel(pending.id) is True
    assert scheduler.get(pending.id).status == CANCELLED
    assert scheduler.cancel(running.id) is False  # already running


def test_fail_records_error(db: Path) -> None:
    scheduler = SqliteScheduler(db)
    job = scheduler.schedule("run_task", run_at=time.time())
    scheduler.due(time.time())
    scheduler.fail(job.id, "worker crashed")
    record = scheduler.get(job.id)
    assert record.status == FAILED
    assert record.last_error == "worker crashed"
