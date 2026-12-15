"""SkillStore - versioned skills with append-only rollback (Phase 6).

A rollback is a NEW version whose content is the old version's: history is
never rewritten, so every state remains inspectable and reversible.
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
class SkillVersion:
    id: str
    name: str
    version: int
    content: str
    created_at: str
    note: str | None


class SkillStore:
    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path

    def save(self, name: str, content: str, note: str = "") -> SkillVersion:
        skill_id = new_id("skill_")
        now = _now_iso()
        with connect_wal(self.db_path) as conn, transaction(conn):
            row = conn.execute(
                "SELECT COALESCE(MAX(version), 0) FROM skills WHERE name = ?", (name,)
            ).fetchone()
            version = int(row[0]) + 1
            conn.execute(
                """
                INSERT INTO skills (id, name, version, content, created_at, note)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (skill_id, name, version, content, now, note),
            )
        saved = self.get(name, version)
        assert saved is not None
        return saved

    def get(self, name: str, version: int) -> SkillVersion | None:
        with connect_wal(self.db_path) as conn:
            row = conn.execute(
                """
                SELECT id, name, version, content, created_at, note
                FROM skills WHERE name = ? AND version = ?
                """,
                (name, version),
            ).fetchone()
        return _row_to_skill(row) if row else None

    def latest(self, name: str) -> SkillVersion | None:
        versions = self.versions(name)
        return versions[-1] if versions else None

    def versions(self, name: str) -> list[SkillVersion]:
        with connect_wal(self.db_path) as conn:
            rows = conn.execute(
                """
                SELECT id, name, version, content, created_at, note
                FROM skills WHERE name = ? ORDER BY version
                """,
                (name,),
            ).fetchall()
        return [_row_to_skill(row) for row in rows]

    def rollback(self, name: str, version: int) -> SkillVersion:
        target = self.get(name, version)
        if target is None:
            raise KeyError(f"Unknown skill version: {name} v{version}")
        return self.save(name, target.content, note=f"rollback to v{version}")


def _row_to_skill(row: tuple) -> SkillVersion:  # type: ignore[type-arg]
    return SkillVersion(
        id=str(row[0]),
        name=str(row[1]),
        version=int(row[2]),
        content=str(row[3]),
        created_at=str(row[4]),
        note=row[5],
    )
