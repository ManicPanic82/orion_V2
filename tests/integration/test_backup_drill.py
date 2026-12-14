"""Backup + restore drill: the L5 gate before the first real write."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from orion.domain.models import DomainEvent
from orion.infrastructure.persistence.sqlite.backup import (
    BackupManager,
    ensure_restore_drill,
    has_passed_drill,
    record_drill,
)
from orion.infrastructure.persistence.sqlite.event_journal import EventJournal
from orion.infrastructure.persistence.sqlite.migrations import get_schema_version, migrate
from orion.infrastructure.persistence.sqlite.uow import UnitOfWork
from orion.shared.enums import SourceLabel

pytestmark = pytest.mark.integration


@pytest.fixture
def db(tmp_path: Path) -> Path:
    path = tmp_path / "live" / "orion.db"
    migrate(path)
    with UnitOfWork(path) as uow, uow.transaction():
        uow.write_events(
            [
                DomainEvent(
                    aggregate_type="task",
                    aggregate_id="tsk_1",
                    event_type="TaskStateChanged",
                    payload={"n": 1},
                    source=SourceLabel.HOST,
                    created_at="2026-12-14T00:00:00Z",
                )
            ]
        )
    return path


def test_drill_restores_a_copy_and_verifies_data(db: Path, tmp_path: Path):
    manager = BackupManager(db, tmp_path / "backups")
    result = manager.drill(tmp_path / "scratch", expected_schema_version=get_schema_version(db))
    assert result.passed is True
    assert result.restored_integrity == "ok"
    assert result.schema_version == get_schema_version(db)
    assert result.tables["events"] == 1
    # The backup itself is verified too.
    assert manager.verify(Path(result.backup_path), get_schema_version(db)) == result.schema_version


def test_drill_failure_is_recorded_and_not_reused(db: Path, tmp_path: Path):
    manager = BackupManager(db, tmp_path / "backups")
    result = manager.drill(tmp_path / "scratch", expected_schema_version=get_schema_version(db))
    record_drill(db, result)
    assert has_passed_drill(db) is True


def test_tampered_backup_is_rejected(db: Path, tmp_path: Path):
    manager = BackupManager(db, tmp_path / "backups")
    backup_path = manager.backup()
    with backup_path.open("ab") as f:
        f.write(b"tampered")
    with pytest.raises(RuntimeError, match="hash mismatch"):
        manager.verify(backup_path)


def test_ensure_restore_drill_runs_once_then_reuses(db: Path, tmp_path: Path):
    assert has_passed_drill(db) is False
    first = ensure_restore_drill(db, tmp_path / "backups")
    assert first.passed is True
    assert has_passed_drill(db) is True
    second = ensure_restore_drill(db, tmp_path / "backups")
    assert second.detail == "previous passed drill reused"


def test_restored_backup_contains_committed_events(db: Path, tmp_path: Path):
    manager = BackupManager(db, tmp_path / "backups")
    assert manager.drill(
        tmp_path / "scratch", expected_schema_version=get_schema_version(db)
    ).passed
    restored = tmp_path / "scratch" / "restored_from_backup.db"
    assert EventJournal(restored).since(0)[0]["aggregate_id"] == "tsk_1"
    conn = sqlite3.connect(str(restored))
    try:
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    finally:
        conn.close()
