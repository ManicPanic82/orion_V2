"""Experience records - what past runs taught us (Phase 6).

The task engine records one experience per finished objective (outcome plus
details). Experiences are advisory context for future work; they never
override host evidence.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from orion.infrastructure.persistence.sqlite.connection import connect_wal, transaction
from orion.shared.ids import new_id


@dataclass(frozen=True)
class Experience:
    id: str
    summary: str
    outcome: str
    task_id: str | None
    details: dict[str, Any]
    created_at: str


class ExperienceStore:
    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path

    def record(
        self,
        summary: str,
        outcome: str,
        task_id: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> Experience:
        experience_id = new_id("exp_")
        now = datetime.now(UTC).isoformat()
        with connect_wal(self.db_path) as conn, transaction(conn):
            conn.execute(
                """
                INSERT INTO experiences (id, summary, outcome, task_id, details, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (experience_id, summary, outcome, task_id, json.dumps(details or {}), now),
            )
        return Experience(experience_id, summary, outcome, task_id, details or {}, now)

    def recent(self, limit: int = 20) -> list[Experience]:
        with connect_wal(self.db_path) as conn:
            rows = conn.execute(
                """
                SELECT id, summary, outcome, task_id, details, created_at
                FROM experiences ORDER BY rowid DESC LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [_row_to_experience(row) for row in rows]

    def for_task(self, task_id: str) -> list[Experience]:
        with connect_wal(self.db_path) as conn:
            rows = conn.execute(
                """
                SELECT id, summary, outcome, task_id, details, created_at
                FROM experiences WHERE task_id = ? ORDER BY rowid
                """,
                (task_id,),
            ).fetchall()
        return [_row_to_experience(row) for row in rows]


def _row_to_experience(row: tuple[Any, ...]) -> Experience:
    return Experience(
        id=str(row[0]),
        summary=str(row[1]),
        outcome=str(row[2]),
        task_id=row[3],
        details=json.loads(row[4]) if row[4] else {},
        created_at=str(row[5]),
    )
