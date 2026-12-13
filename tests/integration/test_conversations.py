"""Conversation store: persistent chat history (migration 007)."""

from __future__ import annotations

from pathlib import Path

import pytest

from orion.infrastructure.persistence.sqlite.conversations import ConversationStore
from orion.infrastructure.persistence.sqlite.migrations import migrate

pytestmark = pytest.mark.integration


@pytest.fixture
def db(tmp_path: Path) -> Path:
    path = tmp_path / "chat.db"
    migrate(path)
    return path


def test_create_append_and_read(db: Path) -> None:
    store = ConversationStore(db)
    conversation = store.create(title="First chat", model_id="orion-heretic-q4km")
    assert conversation.title == "First chat"

    store.append_message(conversation.id, "user", "hello")
    store.append_message(conversation.id, "assistant", "hi there", tokens=3)

    messages = store.messages(conversation.id)
    assert [(m.role, m.content) for m in messages] == [
        ("user", "hello"),
        ("assistant", "hi there"),
    ]
    assert messages[1].tokens == 3


def test_history_survives_restart(db: Path) -> None:
    conversation = ConversationStore(db).create(title="persisted")
    ConversationStore(db).append_message(conversation.id, "user", "remember me")

    restarted = ConversationStore(db)  # new process equivalent
    assert [m.content for m in restarted.messages(conversation.id)] == ["remember me"]
    assert restarted.get(conversation.id).title == "persisted"  # type: ignore[union-attr]


def test_list_orders_by_recent_activity(db: Path) -> None:
    import time

    store = ConversationStore(db)
    first = store.create(title="older")
    second = store.create(title="newer")
    time.sleep(0.002)  # ensure the activity timestamp is strictly later
    store.append_message(first.id, "user", "bump the older one")
    listed = store.list_conversations()
    assert [c.id for c in listed][:2] == [first.id, second.id]


def test_rename_and_archive(db: Path) -> None:
    store = ConversationStore(db)
    conversation = store.create()
    store.rename(conversation.id, "renamed")
    assert store.get(conversation.id).title == "renamed"  # type: ignore[union-attr]
    store.archive(conversation.id)
    assert store.get(conversation.id).archived is True  # type: ignore[union-attr]
    assert store.list_conversations() == []
    assert [c.id for c in store.list_conversations(include_archived=True)] == [conversation.id]


def test_messages_are_scoped_per_conversation(db: Path) -> None:
    store = ConversationStore(db)
    a = store.create()
    b = store.create()
    store.append_message(a.id, "user", "for a")
    store.append_message(b.id, "user", "for b")
    assert [m.content for m in store.messages(a.id)] == ["for a"]
    assert [m.content for m in store.messages(b.id)] == ["for b"]
