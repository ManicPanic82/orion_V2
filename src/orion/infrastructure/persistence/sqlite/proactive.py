"""Proactive initiative history: budgets and dedup survive restart."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

from orion.application.proactive.policy import InitiativeRecord
from orion.infrastructure.persistence.sqlite.connection import connect_wal, transaction
from orion.shared.ids import new_id


class ProactiveLogStore:
    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path

    def record(self, category: str, subject: str, title: str, fingerprint: str) -> str:
        initiative_id = new_id("pro_")
        with connect_wal(self.db_path) as conn, transaction(conn):
            conn.execute(
                """
                INSERT INTO proactive_initiatives
                (id, category, subject, title, fingerprint, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    initiative_id,
                    category,
                    subject,
                    title,
                    fingerprint,
                    datetime.now(UTC).isoformat(),
                ),
            )
        return initiative_id

    def recent(self, days: int = 2, limit: int = 1000) -> list[InitiativeRecord]:
        since = (datetime.now(UTC) - timedelta(days=days)).isoformat()
        with connect_wal(self.db_path) as conn:
            rows = conn.execute(
                """
                SELECT fingerprint, category, created_at
                FROM proactive_initiatives
                WHERE created_at >= ?
                ORDER BY rowid DESC LIMIT ?
                """,
                (since, limit),
            ).fetchall()
        return [
            InitiativeRecord(
                fingerprint=str(row[0]),
                category=str(row[1]),
                created_at=datetime.fromisoformat(str(row[2])),
            )
            for row in rows
        ]
