"""Project notes store: Activity detail annotations survive restart."""

from __future__ import annotations

from pathlib import Path

import pytest

from orion.infrastructure.persistence.sqlite.migrations import migrate
from orion.infrastructure.persistence.sqlite.project_notes import ProjectNoteStore

pytestmark = pytest.mark.integration


def test_add_and_list_notes(tmp_path: Path):
    db = tmp_path / "notes.db"
    migrate(db)
    store = ProjectNoteStore(db)
    store.add("first", "obj_1")
    store.add("second", "obj_1")
    store.add("other", "obj_2")

    assert [n.content for n in store.list_for("obj_1")] == ["first", "second"]
    assert [n.content for n in store.list_for("obj_2")] == ["other"]
    assert store.list_for("obj_missing") == []


def test_notes_survive_restart(tmp_path: Path):
    db = tmp_path / "notes.db"
    migrate(db)
    ProjectNoteStore(db).add("remember me", "obj_1")
    restarted = ProjectNoteStore(db)
    assert [n.content for n in restarted.list_for("obj_1")] == ["remember me"]
