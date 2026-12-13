"""EventJournal — read side of the durable events outbox.

The ``events`` table (migration 001) is the durable, ordered log the UI
resyncs from: a client that reconnects asks for everything after its last
applied ``seq`` and reapplies it, so the displayed state is accurate
within one round-trip (Phase 1 reconnect < 2 s). Writes go through
:class:`orion.infrastructure.persistence.sqlite.uow.UnitOfWork` in the same
transaction as the state change; this module only reads.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from orion.domain.models import DomainEvent
from orion.infrastructure.persistence.sqlite.connection import connect_wal, transaction
from orion.infrastructure.persistence.sqlite.uow import insert_event

DEFAULT_LIMIT = 500


def append_event(db_path: Path, event: DomainEvent) -> int:
    """Append one event outside a UnitOfWork (runtime-level events)."""
    with connect_wal(db_path) as conn, transaction(conn):
        return insert_event(conn, event)


class EventJournal:
    """Read-only cursor over committed events."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path

    def last_seq(self) -> int:
        with connect_wal(self.db_path) as conn:
            row = conn.execute("SELECT COALESCE(MAX(seq), 0) FROM events").fetchone()
        return int(row[0]) if row else 0

    def since(self, seq: int, limit: int = DEFAULT_LIMIT) -> list[dict[str, Any]]:
        """Events with seq > ``seq``, oldest first (bounded by ``limit``)."""
        with connect_wal(self.db_path) as conn:
            rows = conn.execute(
                """
                SELECT seq, aggregate_type, aggregate_id, event_type, payload,
                       source, correlation_id, causation_id, level,
                       user_visible, notification_kind, created_at
                FROM events
                WHERE seq > ?
                ORDER BY seq
                LIMIT ?
                """,
                (seq, limit),
            ).fetchall()
        return [_row_to_dict(row) for row in rows]

    def iter_since(self, seq: int, limit: int = DEFAULT_LIMIT) -> Iterator[dict[str, Any]]:
        """Page through everything after ``seq`` until the journal is drained."""
        cursor = seq
        while True:
            page = self.since(cursor, limit)
            if not page:
                return
            yield from page
            cursor = int(page[-1]["seq"])


def _row_to_dict(row: tuple[Any, ...]) -> dict[str, Any]:
    return {
        "seq": int(row[0]),
        "aggregate_type": row[1],
        "aggregate_id": row[2],
        "event_type": row[3],
        "payload": json.loads(row[4]) if row[4] else {},
        "source": row[5],
        "correlation_id": row[6],
        "causation_id": row[7],
        "level": row[8],
        "user_visible": bool(row[9]),
        "notification_kind": row[10],
        "created_at": row[11],
    }
