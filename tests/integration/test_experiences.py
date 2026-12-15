"""Experience records: past runs inform future ones and survive restart."""

from __future__ import annotations

from pathlib import Path

import pytest

from orion.infrastructure.persistence.sqlite.experiences import ExperienceStore
from orion.infrastructure.persistence.sqlite.migrations import migrate

pytestmark = pytest.mark.integration


@pytest.fixture
def store(tmp_path: Path) -> ExperienceStore:
    db = tmp_path / "exp.db"
    migrate(db)
    return ExperienceStore(db)


def test_record_and_recent(store: ExperienceStore):
    store.record("first run", "verified", task_id="obj_1", details={"steps": 2})
    second = store.record("second run", "failed", task_id="obj_2")
    recent = store.recent()
    assert [e.id for e in recent] == [second.id, store.recent()[1].id]
    assert recent[0].outcome == "failed"
    assert recent[1].details == {"steps": 2}


def test_for_task(store: ExperienceStore):
    store.record("a", "verified", task_id="obj_1")
    store.record("b", "partial", task_id="obj_1")
    store.record("c", "failed", task_id="obj_2")
    assert [e.summary for e in store.for_task("obj_1")] == ["a", "b"]


def test_survives_restart(tmp_path: Path):
    db = tmp_path / "exp.db"
    migrate(db)
    ExperienceStore(db).record("durable lesson", "verified")
    assert ExperienceStore(db).recent()[0].summary == "durable lesson"
