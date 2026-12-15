"""MemoryStore - five memory kinds with provenance, FTS5 retrieval, deletion.

ROADMAP §7 rules enforced here:

- every record keeps its source label and confidence;
- an inferred record (source HOST) is NEVER user-confirmed: ``last_confirmed_at``
  is only set by an explicit user confirmation;
- contradictions are stored on both sides and surfaced, never silently merged;
- deletion removes the record (the FTS5 triggers drop its index entry) and
  nulls any contradiction references pointing at it.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from orion.infrastructure.persistence.sqlite.connection import connect_wal, transaction
from orion.shared.enums import MemoryKind, SourceLabel
from orion.shared.ids import new_memory_id


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


@dataclass(frozen=True)
class MemoryEntry:
    id: str
    kind: str
    content: str
    source: str
    confidence: float
    scope: str | None
    created_at: str
    last_confirmed_at: str | None
    contradiction_ids: list[str]
    suppression_level: str

    @property
    def inferred(self) -> bool:
        return self.source != SourceLabel.USER.value

    @property
    def unconfirmed(self) -> bool:
        return self.last_confirmed_at is None


@dataclass(frozen=True)
class SearchHit:
    entry: MemoryEntry
    rank: float


def _fts_query(text: str) -> str:
    """Build a forgiving FTS5 query from free text (OR of distinctive terms)."""
    terms = re.findall(r"[A-Za-z0-9_]{3,}", text.lower())[:12]
    if not terms:
        return '""'
    return " OR ".join(f'"{t}"' for t in terms)


class MemoryStore:
    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path

    # -- write ---------------------------------------------------------
    def add(
        self,
        content: str,
        kind: MemoryKind,
        source: SourceLabel,
        confidence: float = 1.0,
        scope: str | None = None,
    ) -> MemoryEntry:
        memory_id = new_memory_id()
        now = _now_iso()
        with connect_wal(self.db_path) as conn, transaction(conn):
            conn.execute(
                """
                INSERT INTO memories
                (id, kind, content, source, confidence, scope, created_at,
                 last_confirmed_at, contradiction_ids, suppression_level)
                VALUES (?, ?, ?, ?, ?, ?, ?, NULL, NULL, 'none')
                """,
                (memory_id, kind.value, content, source.value, confidence, scope, now),
            )
        entry = self.get(memory_id)
        assert entry is not None
        return entry

    def confirm(self, memory_id: str, *, user: bool = False) -> MemoryEntry:
        """Explicit user confirmation only - inference is never confirmation."""
        if not user:
            raise PermissionError("Only an explicit user action can confirm a memory")
        with connect_wal(self.db_path) as conn, transaction(conn):
            conn.execute(
                "UPDATE memories SET last_confirmed_at = ? WHERE id = ?",
                (_now_iso(), memory_id),
            )
        entry = self.get(memory_id)
        if entry is None:
            raise KeyError(f"Unknown memory: {memory_id}")
        return entry

    def correct(self, memory_id: str, new_content: str) -> MemoryEntry:
        """User correction: content replaced, provenance kept."""
        with connect_wal(self.db_path) as conn, transaction(conn):
            conn.execute("UPDATE memories SET content = ? WHERE id = ?", (new_content, memory_id))
        entry = self.get(memory_id)
        if entry is None:
            raise KeyError(f"Unknown memory: {memory_id}")
        return entry

    def mark_contradiction(self, first_id: str, second_id: str) -> None:
        with connect_wal(self.db_path) as conn, transaction(conn):
            for left, right in ((first_id, second_id), (second_id, first_id)):
                row = conn.execute(
                    "SELECT contradiction_ids FROM memories WHERE id = ?", (left,)
                ).fetchone()
                ids = json.loads(row[0]) if row and row[0] else []
                if right not in ids:
                    ids.append(right)
                conn.execute(
                    "UPDATE memories SET contradiction_ids = ? WHERE id = ?",
                    (json.dumps(ids), left),
                )

    def delete(self, memory_id: str) -> bool:
        with connect_wal(self.db_path) as conn, transaction(conn):
            row = conn.execute(
                "SELECT contradiction_ids FROM memories WHERE id = ?", (memory_id,)
            ).fetchone()
            if row is None:
                return False
            for other in json.loads(row[0]) if row[0] else []:
                other_row = conn.execute(
                    "SELECT contradiction_ids FROM memories WHERE id = ?", (other,)
                ).fetchone()
                if other_row is not None:
                    remaining = [
                        i
                        for i in (json.loads(other_row[0]) if other_row[0] else [])
                        if i != memory_id
                    ]
                    conn.execute(
                        "UPDATE memories SET contradiction_ids = ? WHERE id = ?",
                        (json.dumps(remaining) if remaining else None, other),
                    )
            conn.execute("DELETE FROM memories WHERE id = ?", (memory_id,))
        return True

    # -- read ----------------------------------------------------------
    def get(self, memory_id: str) -> MemoryEntry | None:
        with connect_wal(self.db_path) as conn:
            row = conn.execute(
                """
                SELECT id, kind, content, source, confidence, scope, created_at,
                       last_confirmed_at, contradiction_ids, suppression_level
                FROM memories WHERE id = ?
                """,
                (memory_id,),
            ).fetchone()
        return _row_to_entry(row) if row else None

    def search(self, query: str, limit: int = 20) -> list[SearchHit]:
        with connect_wal(self.db_path) as conn:
            rows = conn.execute(
                """
                SELECT m.id, m.kind, m.content, m.source, m.confidence, m.scope,
                       m.created_at, m.last_confirmed_at, m.contradiction_ids,
                       m.suppression_level, bm25(memories_fts) AS rank
                FROM memories_fts
                JOIN memories m ON m.rowid = memories_fts.rowid
                WHERE memories_fts MATCH ?
                ORDER BY rank
                LIMIT ?
                """,
                (_fts_query(query), limit),
            ).fetchall()
        return [SearchHit(entry=_row_to_entry(row[:10]), rank=float(row[10])) for row in rows]

    def list_all(
        self, kind: MemoryKind | None = None, scope: str | None = None, limit: int = 100
    ) -> list[MemoryEntry]:
        clauses: list[str] = []
        params: list[Any] = []
        if kind is not None:
            clauses.append("kind = ?")
            params.append(kind.value)
        if scope is not None:
            clauses.append("scope = ?")
            params.append(scope)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with connect_wal(self.db_path) as conn:
            rows = conn.execute(
                f"""
                SELECT id, kind, content, source, confidence, scope, created_at,
                       last_confirmed_at, contradiction_ids, suppression_level
                FROM memories {where}
                ORDER BY rowid DESC LIMIT ?
                """,
                (*params, limit),
            ).fetchall()
        return [_row_to_entry(row) for row in rows]

    def contradictions(self) -> list[MemoryEntry]:
        with connect_wal(self.db_path) as conn:
            rows = conn.execute(
                """
                SELECT id, kind, content, source, confidence, scope, created_at,
                       last_confirmed_at, contradiction_ids, suppression_level
                FROM memories
                WHERE contradiction_ids IS NOT NULL AND contradiction_ids != '[]'
                ORDER BY rowid
                """
            ).fetchall()
        return [_row_to_entry(row) for row in rows]

    def export(self) -> list[dict[str, Any]]:
        return [entry.__dict__ for entry in self.list_all(limit=100_000)]

    def apply_retention(self, keep_days: int) -> int:
        """Delete unconfirmed records older than keep_days (confirmed are kept)."""
        cutoff = (datetime.now(UTC) - timedelta(days=keep_days)).isoformat()
        with connect_wal(self.db_path) as conn, transaction(conn):
            rows = conn.execute(
                "SELECT id FROM memories WHERE created_at < ? AND last_confirmed_at IS NULL",
                (cutoff,),
            ).fetchall()
        for (memory_id,) in rows:
            self.delete(memory_id)
        return len(rows)


def _row_to_entry(row: tuple[Any, ...]) -> MemoryEntry:
    return MemoryEntry(
        id=str(row[0]),
        kind=str(row[1]),
        content=str(row[2]),
        source=str(row[3]),
        confidence=float(row[4]),
        scope=row[5],
        created_at=str(row[6]),
        last_confirmed_at=row[7],
        contradiction_ids=json.loads(row[8]) if row[8] else [],
        suppression_level=str(row[9] or "none"),
    )
