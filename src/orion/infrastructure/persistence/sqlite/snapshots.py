"""File pre-image snapshots (RULE-A: snapshot BEFORE a mutating dispatch).

Stored in the existing ``snapshots`` table as a JSON payload with the file
content (base64), its SHA-256 and size. Restore writes atomically
(temp file + os.replace) and re-verifies the hash, so a partial restore can
never replace a good file.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from orion.infrastructure.persistence.sqlite.connection import connect_wal, transaction
from orion.shared.ids import new_snapshot_id

DEFAULT_MAX_SNAPSHOT_BYTES = 20 * 1024 * 1024


@dataclass(frozen=True)
class SnapshotRecord:
    id: str
    aggregate_id: str | None
    snapshot_type: str
    payload: dict[str, Any]
    created_at: str


class SnapshotStore:
    def __init__(self, db_path: Path, max_bytes: int = DEFAULT_MAX_SNAPSHOT_BYTES) -> None:
        self.db_path = db_path
        self.max_bytes = max_bytes

    def snapshot_file(self, path: Path, aggregate_id: str = "") -> str:
        """Store a pre-image of ``path``; return the snapshot id."""
        resolved = Path(path).resolve()
        data = resolved.read_bytes()
        if len(data) > self.max_bytes:
            raise ValueError(f"File too large to snapshot: {len(data)} > {self.max_bytes} bytes")
        snapshot_id = new_snapshot_id()
        now = datetime.now(UTC).isoformat()
        payload = {
            "path": str(resolved),
            "sha256": hashlib.sha256(data).hexdigest(),
            "size": len(data),
            "content_b64": base64.b64encode(data).decode("ascii"),
        }
        with connect_wal(self.db_path) as conn, transaction(conn):
            conn.execute(
                """
                INSERT INTO snapshots (id, aggregate_id, snapshot_type, payload, created_at, expires_at)
                VALUES (?, ?, 'file_preimage', ?, ?, NULL)
                """,
                (snapshot_id, aggregate_id or None, json.dumps(payload), now),
            )
        return snapshot_id

    def get(self, snapshot_id: str) -> SnapshotRecord | None:
        with connect_wal(self.db_path) as conn:
            row = conn.execute(
                """
                SELECT id, aggregate_id, snapshot_type, payload, created_at
                FROM snapshots WHERE id = ?
                """,
                (snapshot_id,),
            ).fetchone()
        if row is None:
            return None
        return SnapshotRecord(
            id=str(row[0]),
            aggregate_id=row[1],
            snapshot_type=str(row[2]),
            payload=json.loads(row[3]),
            created_at=str(row[4]),
        )

    def restore(self, snapshot_id: str, target: Path | None = None) -> Path:
        """Atomically restore a file from its snapshot; verify the hash after."""
        record = self.get(snapshot_id)
        if record is None:
            raise KeyError(f"Unknown snapshot: {snapshot_id}")
        if record.snapshot_type != "file_preimage":
            raise ValueError(f"Snapshot {snapshot_id} is not a file pre-image")
        payload = record.payload
        destination = Path(target) if target is not None else Path(str(payload["path"]))
        data = base64.b64decode(str(payload["content_b64"]))
        expected = str(payload["sha256"])
        if hashlib.sha256(data).hexdigest() != expected:
            raise ValueError(f"Snapshot {snapshot_id} content is corrupt")

        destination.parent.mkdir(parents=True, exist_ok=True)
        temp = destination.with_name(destination.name + ".orion-restore.tmp")
        try:
            temp.write_bytes(data)
            if hashlib.sha256(temp.read_bytes()).hexdigest() != expected:
                raise ValueError("Restore verification failed before replace")
            os.replace(temp, destination)
        finally:
            if temp.exists():
                temp.unlink(missing_ok=True)
        return destination
