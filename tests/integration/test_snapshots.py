"""Snapshot store: pre-image captured before a mutating dispatch, atomic restore."""

from __future__ import annotations

from pathlib import Path

import pytest

from orion.infrastructure.persistence.sqlite.migrations import migrate
from orion.infrastructure.persistence.sqlite.snapshots import SnapshotStore

pytestmark = pytest.mark.integration


@pytest.fixture
def store(tmp_path: Path) -> SnapshotStore:
    db = tmp_path / "snapshots.db"
    migrate(db)
    return SnapshotStore(db)


def test_snapshot_then_restore_returns_original(store: SnapshotStore, tmp_path: Path):
    target = tmp_path / "notes.txt"
    target.write_text("original content", encoding="utf-8")

    snapshot_id = store.snapshot_file(target, aggregate_id="act_1")
    target.write_text("corrupted by a bad write", encoding="utf-8")

    restored = store.restore(snapshot_id)
    assert restored == target.resolve()
    assert target.read_text(encoding="utf-8") == "original content"


def test_restore_to_alternate_target(store: SnapshotStore, tmp_path: Path):
    target = tmp_path / "a.txt"
    target.write_text("payload", encoding="utf-8")
    snapshot_id = store.snapshot_file(target)
    alternate = tmp_path / "b.txt"
    store.restore(snapshot_id, alternate)
    assert alternate.read_text(encoding="utf-8") == "payload"
    assert not (tmp_path / "b.txt.orion-restore.tmp").exists()


def test_snapshot_survives_restart(store: SnapshotStore, tmp_path: Path):
    target = tmp_path / "a.txt"
    target.write_text("durable", encoding="utf-8")
    snapshot_id = store.snapshot_file(target)
    restarted = SnapshotStore(store.db_path)  # new process equivalent
    target.write_text("changed", encoding="utf-8")
    restarted.restore(snapshot_id)
    assert target.read_text(encoding="utf-8") == "durable"


def test_missing_snapshot_raises(store: SnapshotStore):
    with pytest.raises(KeyError, match="Unknown snapshot"):
        store.restore("snap_missing")


def test_oversize_file_rejected(tmp_path: Path):
    db = tmp_path / "snapshots.db"
    migrate(db)
    store = SnapshotStore(db, max_bytes=10)
    target = tmp_path / "big.bin"
    target.write_bytes(b"x" * 11)
    with pytest.raises(ValueError, match="too large"):
        store.snapshot_file(target)


def test_corrupt_snapshot_refuses_restore(store: SnapshotStore, tmp_path: Path):
    from orion.infrastructure.persistence.sqlite.connection import connect_wal, transaction

    target = tmp_path / "a.txt"
    target.write_text("good", encoding="utf-8")
    snapshot_id = store.snapshot_file(target)
    # Tamper with the stored payload: restore must refuse, not overwrite.
    with connect_wal(store.db_path) as conn, transaction(conn):
        conn.execute(
            "UPDATE snapshots SET payload = replace(payload, 'Z29vZA==', 'YmFk') WHERE id = ?",
            (snapshot_id,),
        )
    with pytest.raises(ValueError, match="corrupt"):
        store.restore(snapshot_id)
