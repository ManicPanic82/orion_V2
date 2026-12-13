"""Conversation store — persistent chat history (migration 007).

The resident is the single writer: the UI never touches this store.
Messages are append-only; a conversation's updated_at tracks activity.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from orion.infrastructure.persistence.sqlite.connection import connect_wal, transaction
from orion.shared.ids import new_conversation_id, new_message_id


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


@dataclass(frozen=True)
class ConversationRecord:
    id: str
    title: str
    model_id: str | None
    archived: bool
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class MessageRecord:
    id: str
    conversation_id: str
    role: str
    content: str
    source: str
    tokens: int | None
    created_at: str


class ConversationStore:
    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path

    def create(self, title: str = "", model_id: str | None = None) -> ConversationRecord:
        conversation_id = new_conversation_id()
        now = _now_iso()
        with connect_wal(self.db_path) as conn, transaction(conn):
            conn.execute(
                """
                INSERT INTO conversations (id, title, model_id, archived, created_at, updated_at)
                VALUES (?, ?, ?, 0, ?, ?)
                """,
                (conversation_id, title, model_id, now, now),
            )
        record = self.get(conversation_id)
        assert record is not None
        return record

    def get(self, conversation_id: str) -> ConversationRecord | None:
        with connect_wal(self.db_path) as conn:
            row = conn.execute(
                """
                SELECT id, title, model_id, archived, created_at, updated_at
                FROM conversations WHERE id = ?
                """,
                (conversation_id,),
            ).fetchone()
        return _row_to_conversation(row) if row else None

    def list_conversations(
        self, include_archived: bool = False, limit: int = 50
    ) -> list[ConversationRecord]:
        query = """
            SELECT id, title, model_id, archived, created_at, updated_at
            FROM conversations
            {where}
            ORDER BY updated_at DESC, rowid DESC
            LIMIT ?
        """.format(where="" if include_archived else "WHERE archived = 0")
        with connect_wal(self.db_path) as conn:
            rows = conn.execute(query, (limit,)).fetchall()
        return [_row_to_conversation(row) for row in rows]

    def append_message(
        self,
        conversation_id: str,
        role: str,
        content: str,
        source: str = "user",
        tokens: int | None = None,
    ) -> MessageRecord:
        message_id = new_message_id()
        now = _now_iso()
        with connect_wal(self.db_path) as conn, transaction(conn):
            conn.execute(
                """
                INSERT INTO messages (id, conversation_id, role, content, source, tokens, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (message_id, conversation_id, role, content, source, tokens, now),
            )
            conn.execute(
                "UPDATE conversations SET updated_at = ? WHERE id = ?", (now, conversation_id)
            )
        return MessageRecord(
            id=message_id,
            conversation_id=conversation_id,
            role=role,
            content=content,
            source=source,
            tokens=tokens,
            created_at=now,
        )

    def messages(self, conversation_id: str, limit: int = 500) -> list[MessageRecord]:
        with connect_wal(self.db_path) as conn:
            rows = conn.execute(
                """
                SELECT id, conversation_id, role, content, source, tokens, created_at
                FROM messages WHERE conversation_id = ?
                ORDER BY rowid
                LIMIT ?
                """,
                (conversation_id, limit),
            ).fetchall()
        return [
            MessageRecord(
                id=row[0],
                conversation_id=row[1],
                role=row[2],
                content=row[3],
                source=row[4],
                tokens=row[5],
                created_at=row[6],
            )
            for row in rows
        ]

    def rename(self, conversation_id: str, title: str) -> None:
        with connect_wal(self.db_path) as conn, transaction(conn):
            conn.execute(
                "UPDATE conversations SET title = ?, updated_at = ? WHERE id = ?",
                (title, _now_iso(), conversation_id),
            )

    def archive(self, conversation_id: str) -> None:
        with connect_wal(self.db_path) as conn, transaction(conn):
            conn.execute(
                "UPDATE conversations SET archived = 1, updated_at = ? WHERE id = ?",
                (_now_iso(), conversation_id),
            )


def _row_to_conversation(row: tuple[Any, ...]) -> ConversationRecord:
    return ConversationRecord(
        id=str(row[0]),
        title=str(row[1]),
        model_id=row[2],
        archived=bool(row[3]),
        created_at=str(row[4]),
        updated_at=str(row[5]),
    )
