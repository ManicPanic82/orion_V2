"""SQLite UoW integration — state change + outbox in ONE transaction."""

from __future__ import annotations

from pathlib import Path

import pytest

from orion.domain.models import DomainEvent, Objective, Task
from orion.shared.enums import SourceLabel, TaskState

pytestmark = pytest.mark.integration


def test_migrations_and_wal(tmp_path: Path):
    from orion.infrastructure.persistence.sqlite.connection import connect_wal, integrity_check
    from orion.infrastructure.persistence.sqlite.migrations import get_schema_version, migrate

    db = tmp_path / "test.db"
    v = migrate(db)
    assert v >= 4
    assert get_schema_version(db) == v
    conn = connect_wal(db)
    try:
        mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
        assert mode.lower() == "wal"
        assert integrity_check(conn) == "ok"
    finally:
        conn.close()


def test_uow_writes_objective_task_and_event(tmp_path: Path):
    import sqlite3 as s

    from orion.infrastructure.persistence.sqlite.migrations import migrate
    from orion.infrastructure.persistence.sqlite.uow import UnitOfWork

    db = tmp_path / "app.db"
    migrate(db)
    obj = Objective(
        intent_text="inspect workspace",
        created_at="2026-12-12T00:00:00Z",
        updated_at="2026-12-12T00:00:00Z",
    )
    task = Task(
        objective_id=obj.id,
        title="inspect",
        state=TaskState.PROPOSED,
        created_at="2026-12-12T00:00:00Z",
        updated_at="2026-12-12T00:00:00Z",
    )
    ev = DomainEvent(
        aggregate_type="task",
        aggregate_id=task.id,
        event_type="TaskStateChanged",
        payload={"state": "proposed"},
        source=SourceLabel.HOST,
        created_at="2026-12-12T00:00:00Z",
    )

    with UnitOfWork(db) as uow, uow.transaction():
        uow.write_objective(obj)
        uow.write_task(task)
        seqs = uow.write_events([ev])

    conn = s.connect(str(db))
    try:
        assert conn.execute("SELECT COUNT(*) FROM objectives").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM tasks").fetchone()[0] == 1
        rows = conn.execute("SELECT seq FROM events ORDER BY seq").fetchall()
        assert [r[0] for r in rows] == seqs
    finally:
        conn.close()
