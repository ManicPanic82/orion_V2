"""Versioned skills with append-only rollback."""

from __future__ import annotations

from pathlib import Path

import pytest

from orion.infrastructure.persistence.sqlite.migrations import migrate
from orion.infrastructure.persistence.sqlite.skills import SkillStore

pytestmark = pytest.mark.integration


@pytest.fixture
def store(tmp_path: Path) -> SkillStore:
    db = tmp_path / "skills.db"
    migrate(db)
    return SkillStore(db)


def test_versions_are_append_only(store: SkillStore):
    v1 = store.save("pdf-extract", "step one")
    v2 = store.save("pdf-extract", "step one improved")
    assert (v1.version, v2.version) == (1, 2)
    assert [v.version for v in store.versions("pdf-extract")] == [1, 2]
    assert store.latest("pdf-extract").content == "step one improved"  # type: ignore[union-attr]


def test_rollback_creates_a_new_version(store: SkillStore):
    store.save("pdf-extract", "step one")
    store.save("pdf-extract", "step one improved")
    rolled = store.rollback("pdf-extract", 1)
    assert rolled.version == 3
    assert rolled.content == "step one"
    assert rolled.note == "rollback to v1"
    # History is intact: nothing was rewritten.
    assert [v.content for v in store.versions("pdf-extract")] == [
        "step one",
        "step one improved",
        "step one",
    ]


def test_unknown_version_rollback_fails(store: SkillStore):
    store.save("pdf-extract", "step one")
    with pytest.raises(KeyError, match="Unknown skill version"):
        store.rollback("pdf-extract", 99)
    assert store.latest("missing") is None
