"""Document search: FTS5 indexing, refresh, deletion."""

from __future__ import annotations

from pathlib import Path

import pytest

from orion.infrastructure.persistence.sqlite.documents import DocumentStore
from orion.infrastructure.persistence.sqlite.migrations import migrate

pytestmark = pytest.mark.integration


@pytest.fixture
def store(tmp_path: Path) -> DocumentStore:
    db = tmp_path / "docs.db"
    migrate(db)
    return DocumentStore(db)


def test_index_and_search(store: DocumentStore, tmp_path: Path):
    doc = tmp_path / "guide.md"
    doc.write_text("The deployment pipeline uses Jenkins on port 8080.", encoding="utf-8")
    record = store.index_file(doc)
    assert record.sha256

    hits = store.search("Jenkins deployment")
    assert hits and hits[0].document.path == str(doc.resolve())
    assert store.search("kubernetes") == []


def test_reindex_replaces_content(store: DocumentStore, tmp_path: Path):
    path = str(tmp_path / "notes.txt")
    store.index_text(path, "alpha content about zebras")
    assert store.search("zebras")
    store.index_text(path, "beta content about giraffes")
    assert store.search("zebras") == []
    assert store.search("giraffes")
    assert len(store.list_documents()) == 1  # upsert by path


def test_delete_removes_from_search(store: DocumentStore, tmp_path: Path):
    path = str(tmp_path / "notes.txt")
    record = store.index_text(path, "unique zebra document")
    assert store.search("zebra")
    assert store.delete(record.id) is True
    assert store.search("zebra") == []
    assert store.delete(record.id) is False


def test_oversize_document_rejected(store: DocumentStore):
    with pytest.raises(ValueError, match="too large"):
        store.index_text("huge.txt", "x" * (1024 * 1024 + 1))
