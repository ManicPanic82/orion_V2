"""Retrieval eval for FTS5 memory search (deterministic, no model).

A frozen corpus and query set; a query passes when the expected memory is in
the top 3 hits (recall@3). The gate requires recall 1.0 because the corpus is
small and unambiguous; a miss is a real regression in tokenisation or ranking.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from orion.infrastructure.persistence.sqlite.memories import MemoryStore
from orion.infrastructure.persistence.sqlite.migrations import migrate
from orion.shared.enums import MemoryKind, SourceLabel

pytestmark = pytest.mark.eval

CORPUS = [
    ("The deployment pipeline uses Jenkins on port 8080", "deploy"),
    ("Ollama serves the heretic model on the GTX 1660", "model"),
    ("SQLite runs in WAL mode with synchronous FULL", "sqlite"),
    ("The named pipe DACL grants only SYSTEM, Administrators and the user", "pipe"),
    ("The task engine retries failed steps as new superseding tasks", "engine"),
    ("Backups use the online backup API, never a file copy", "backup"),
    ("Project Orion is a local-first AI companion", "product"),
    ("The restore drill runs before any file write is enabled", "safety"),
    ("Conversations are stored in the messages table", "chat"),
    ("The GTX 980 is display-only and never used for compute", "gpu"),
]

QUERIES = [
    ("Jenkins deployment port", "deploy"),
    ("which GPU serves the model", "model"),
    ("journal mode synchronous", "sqlite"),
    ("pipe permissions DACL", "pipe"),
    ("retry superseding task", "engine"),
    ("backup API file copy", "backup"),
    ("local-first companion", "product"),
    ("restore drill before write", "safety"),
    ("messages table conversations", "chat"),
    ("GTX 980 compute", "gpu"),
    ("WAL SQLite", "sqlite"),
    ("heretic model GPU", "model"),
]


def test_retrieval_recall_at_3(tmp_path: Path):
    db = tmp_path / "eval.db"
    migrate(db)
    store = MemoryStore(db)
    for content, _tag in CORPUS:
        store.add(content, MemoryKind.PROJECT, SourceLabel.USER)

    hits = 0
    misses: list[str] = []
    for query, tag in QUERIES:
        expected = next(c for c, t in CORPUS if t == tag)
        top = [hit.entry.content for hit in store.search(query, limit=3)]
        if expected in top:
            hits += 1
        else:
            misses.append(f"{query!r} -> expected {expected!r}, got {top}")
    recall = hits / len(QUERIES)
    assert recall == 1.0, f"recall@3={recall:.2f}; misses: {misses}"
