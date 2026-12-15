"""Document search - FTS5 over indexed text documents (Phase 6).

Indexing a file stores its text once (bounded); the FTS5 triggers keep the
index in sync on update/delete. Re-indexing the same path replaces content.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from orion.infrastructure.persistence.sqlite.connection import connect_wal, transaction
from orion.infrastructure.persistence.sqlite.memories import _fts_query
from orion.shared.ids import new_id

MAX_DOCUMENT_BYTES = 1024 * 1024


@dataclass(frozen=True)
class DocumentRecord:
    id: str
    path: str
    title: str | None
    sha256: str
    indexed_at: str


@dataclass(frozen=True)
class DocumentHit:
    document: DocumentRecord
    rank: float


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


class DocumentStore:
    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path

    def index_file(self, path: Path) -> DocumentRecord:
        data = Path(path).read_bytes()
        if len(data) > MAX_DOCUMENT_BYTES:
            raise ValueError(f"Document too large to index: {len(data)} bytes")
        text = data.decode("utf-8", "replace")
        return self.index_text(str(Path(path).resolve()), text)

    def index_text(self, path: str, text: str) -> DocumentRecord:
        if len(text.encode("utf-8", "replace")) > MAX_DOCUMENT_BYTES:
            raise ValueError("Document too large to index")
        digest = hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()
        now = _now_iso()
        title = Path(path).name
        with connect_wal(self.db_path) as conn, transaction(conn):
            row = conn.execute("SELECT id FROM documents WHERE path = ?", (path,)).fetchone()
            if row is None:
                document_id = new_id("doc_")
                conn.execute(
                    """
                    INSERT INTO documents (id, path, title, content, sha256, indexed_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (document_id, path, title, text, digest, now),
                )
            else:
                document_id = str(row[0])
                conn.execute(
                    """
                    UPDATE documents SET title = ?, content = ?, sha256 = ?, indexed_at = ?
                    WHERE id = ?
                    """,
                    (title, text, digest, now, document_id),
                )
        return DocumentRecord(document_id, path, title, digest, now)

    def search(self, query: str, limit: int = 20) -> list[DocumentHit]:
        with connect_wal(self.db_path) as conn:
            rows = conn.execute(
                """
                SELECT d.id, d.path, d.title, d.sha256, d.indexed_at, bm25(documents_fts)
                FROM documents_fts
                JOIN documents d ON d.rowid = documents_fts.rowid
                WHERE documents_fts MATCH ?
                ORDER BY bm25(documents_fts)
                LIMIT ?
                """,
                (_fts_query(query), limit),
            ).fetchall()
        return [
            DocumentHit(
                document=DocumentRecord(
                    id=str(row[0]),
                    path=str(row[1]),
                    title=row[2],
                    sha256=str(row[3]),
                    indexed_at=str(row[4]),
                ),
                rank=float(row[5]),
            )
            for row in rows
        ]

    def list_documents(self, limit: int = 100) -> list[DocumentRecord]:
        with connect_wal(self.db_path) as conn:
            rows = conn.execute(
                """
                SELECT id, path, title, sha256, indexed_at
                FROM documents ORDER BY indexed_at DESC LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [
            DocumentRecord(
                id=str(row[0]),
                path=str(row[1]),
                title=row[2],
                sha256=str(row[3]),
                indexed_at=str(row[4]),
            )
            for row in rows
        ]

    def delete(self, document_id: str) -> bool:
        with connect_wal(self.db_path) as conn, transaction(conn):
            cursor = conn.execute("DELETE FROM documents WHERE id = ?", (document_id,))
            return bool(cursor.rowcount)
