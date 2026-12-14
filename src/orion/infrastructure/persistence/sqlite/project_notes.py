"""Project notes store (migration 004 table; Activity detail shows them).

Notes are keyed by the aggregate they annotate (an objective or task id shown
in Activity). The UI never opens SQLite: it asks the resident over the pipe.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from orion.infrastructure.persistence.sqlite.connection import connect_wal, transaction
from orion.shared.ids import new_id


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


@dataclass(frozen=True)
class ProjectNote:
    id: str
    aggregate_id: str | None
    content: str
    author: str
    created_at: str
    updated_at: str


class ProjectNoteStore:
    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path

    def add(
        self, content: str, aggregate_id: str | None = None, author: str = "user"
    ) -> ProjectNote:
        note_id = new_id("note_")
        now = _now_iso()
        with connect_wal(self.db_path) as conn, transaction(conn):
            conn.execute(
                """
                INSERT INTO project_notes
                (id, objective_id, content, created_at, updated_at, author)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (note_id, aggregate_id, content, now, now, author),
            )
        return ProjectNote(note_id, aggregate_id, content, author, now, now)

    def list_for(self, aggregate_id: str, limit: int = 100) -> list[ProjectNote]:
        with connect_wal(self.db_path) as conn:
            rows = conn.execute(
                """
                SELECT id, objective_id, content, author, created_at, updated_at
                FROM project_notes WHERE objective_id = ?
                ORDER BY rowid LIMIT ?
                """,
                (aggregate_id, limit),
            ).fetchall()
        return [
            ProjectNote(
                id=row[0],
                aggregate_id=row[1],
                content=row[2],
                author=row[3],
                created_at=row[4],
                updated_at=row[5],
            )
            for row in rows
        ]
