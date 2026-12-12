"""Backup + restore drill — online backup verifies, restore recovers rows."""

from __future__ import annotations

import sqlite3 as sqlite3_mod
from pathlib import Path

import pytest

from orion.domain.models import Objective
from orion.infrastructure.persistence.sqlite.backup import BackupManager
from orion.infrastructure.persistence.sqlite.connection import restore_backup
from orion.infrastructure.persistence.sqlite.migrations import migrate
from orion.infrastructure.persistence.sqlite.uow import UnitOfWork

pytestmark = pytest.mark.integration


def test_backup_and_restore_drill(tmp_path: Path):
    db = tmp_path / "live.db"
    schema = migrate(db)
    obj = Objective(
        intent_text="backup drill",
        created_at="2026-12-12T00:00:00Z",
        updated_at="2026-12-12T00:00:00Z",
    )
    with UnitOfWork(db) as uow, uow.transaction():
        uow.write_objective(obj)

    manager = BackupManager(db, tmp_path / "backups")
    backup_path = manager.backup(expected_schema_version=schema)
    assert backup_path.exists()
    assert (tmp_path / "backups" / (backup_path.name + ".sha256")).exists()
    assert manager.list_backups() == [backup_path]

    restored = tmp_path / "restored.db"
    restore_backup(backup_path, restored)
    conn = sqlite3_mod.connect(str(restored))
    try:
        rows = conn.execute("SELECT intent_text FROM objectives").fetchall()
        assert rows == [("backup drill",)]
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    finally:
        conn.close()
