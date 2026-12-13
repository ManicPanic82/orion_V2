"""SqliteScheduler — durable scheduler queue (migration 005).

Jobs survive restart: the queue lives in SQLite, not process memory. A job
claimed as ``running`` by a process that dies is recovered on the next
start as ``pending`` with ``attempts`` incremented (the caller decides
whether the job is idempotent; recovery only returns it to the queue).

Claiming is atomic (``BEGIN IMMEDIATE`` … claim … ``COMMIT``) so two
readers can never run the same job.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from orion.domain.models import DomainEvent
from orion.infrastructure.persistence.sqlite.connection import connect_wal, transaction
from orion.infrastructure.persistence.sqlite.uow import insert_event
from orion.shared.ids import new_task_id

PENDING = "pending"
RUNNING = "running"
DONE = "done"
FAILED = "failed"
CANCELLED = "cancelled"


@dataclass(frozen=True)
class ScheduledJobRecord:
    id: str
    job_type: str
    run_at: float
    priority: int
    payload: dict[str, Any]
    status: str
    attempts: int
    last_error: str | None
    created_at: str
    updated_at: str


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


class SqliteScheduler:
    """Durable priority queue of jobs."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path

    def schedule(
        self,
        job_type: str,
        run_at: float,
        priority: int = 5,
        payload: dict[str, Any] | None = None,
        job_id: str | None = None,
    ) -> ScheduledJobRecord:
        job_id = job_id or f"job_{new_task_id()}"
        now = _now_iso()
        with connect_wal(self.db_path) as conn, transaction(conn):
            conn.execute(
                """
                INSERT INTO scheduled_jobs
                (id, job_type, run_at, priority, payload, status, attempts,
                 last_error, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, 0, NULL, ?, ?)
                """,
                (
                    job_id,
                    job_type,
                    run_at,
                    priority,
                    json.dumps(payload or {}, separators=(",", ":"), sort_keys=True),
                    PENDING,
                    now,
                    now,
                ),
            )
        return self.get(job_id)  # type: ignore[return-value]

    def due(self, now: float, limit: int = 10) -> list[ScheduledJobRecord]:
        """Atomically claim due jobs (pending -> running)."""
        claimed: list[str] = []
        with connect_wal(self.db_path) as conn, transaction(conn):
            rows = conn.execute(
                """
                SELECT id FROM scheduled_jobs
                WHERE status = ? AND run_at <= ?
                ORDER BY run_at, priority, id
                LIMIT ?
                """,
                (PENDING, now, limit),
            ).fetchall()
            claimed = [str(row[0]) for row in rows]
            for job_id in claimed:
                conn.execute(
                    "UPDATE scheduled_jobs SET status = ?, updated_at = ? WHERE id = ?",
                    (RUNNING, _now_iso(), job_id),
                )
        return [record for job_id in claimed if (record := self.get(job_id)) is not None]

    def complete(self, job_id: str, event: DomainEvent | None = None) -> int | None:
        return self._finish(job_id, DONE, error=None, event=event)

    def fail(self, job_id: str, error: str, event: DomainEvent | None = None) -> int | None:
        return self._finish(job_id, FAILED, error=error, event=event)

    def _finish(
        self, job_id: str, status: str, error: str | None, event: DomainEvent | None
    ) -> int | None:
        """Finish a job; optionally append its event in the SAME transaction."""
        with connect_wal(self.db_path) as conn, transaction(conn):
            conn.execute(
                """
                UPDATE scheduled_jobs
                SET status = ?, last_error = COALESCE(?, last_error), updated_at = ?
                WHERE id = ?
                """,
                (status, error, _now_iso(), job_id),
            )
            return insert_event(conn, event) if event is not None else None

    def cancel(self, job_id: str) -> bool:
        with connect_wal(self.db_path) as conn, transaction(conn):
            cursor = conn.execute(
                """
                UPDATE scheduled_jobs SET status = ?, updated_at = ?
                WHERE id = ? AND status = ?
                """,
                (CANCELLED, _now_iso(), job_id, PENDING),
            )
            return bool(cursor.rowcount)

    def recover_interrupted(self) -> list[str]:
        """Return jobs left ``running`` by a dead process to the queue."""
        with connect_wal(self.db_path) as conn, transaction(conn):
            rows = conn.execute(
                """
                UPDATE scheduled_jobs
                SET status = ?, attempts = attempts + 1,
                    last_error = COALESCE(last_error, 'interrupted by restart'),
                    updated_at = ?
                WHERE status = ?
                RETURNING id
                """,
                (PENDING, _now_iso(), RUNNING),
            ).fetchall()
        return [str(row[0]) for row in rows]

    def get(self, job_id: str) -> ScheduledJobRecord | None:
        with connect_wal(self.db_path) as conn:
            row = conn.execute(
                """
                SELECT id, job_type, run_at, priority, payload, status, attempts,
                       last_error, created_at, updated_at
                FROM scheduled_jobs WHERE id = ?
                """,
                (job_id,),
            ).fetchone()
        return _row_to_record(row) if row else None

    def pending_count(self) -> int:
        with connect_wal(self.db_path) as conn:
            row = conn.execute(
                "SELECT COUNT(*) FROM scheduled_jobs WHERE status = ?", (PENDING,)
            ).fetchone()
        return int(row[0]) if row else 0


def _row_to_record(row: tuple[Any, ...]) -> ScheduledJobRecord:
    return ScheduledJobRecord(
        id=str(row[0]),
        job_type=str(row[1]),
        run_at=float(row[2]),
        priority=int(row[3]),
        payload=json.loads(row[4]) if row[4] else {},
        status=str(row[5]),
        attempts=int(row[6]),
        last_error=row[7],
        created_at=str(row[8]),
        updated_at=str(row[9]),
    )
