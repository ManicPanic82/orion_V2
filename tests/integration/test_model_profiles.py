"""Model profile + routing decision persistence with provenance."""

from __future__ import annotations

from pathlib import Path

import pytest

from orion.domain.models import ModelProfile, RoutingDecision
from orion.infrastructure.persistence.sqlite.migrations import migrate
from orion.infrastructure.persistence.sqlite.model_profiles import ModelProfileStore

pytestmark = pytest.mark.integration


@pytest.fixture
def store(tmp_path: Path) -> ModelProfileStore:
    db = tmp_path / "profiles.db"
    migrate(db)
    return ModelProfileStore(db)


def test_upsert_and_get_with_provenance(store: ModelProfileStore):
    profile = ModelProfile(
        id="orion-heretic-q4km",
        task_kind="J1",
        correct_capability_rate=1.0,
        first_token_ms=250.0,
        warm_tokens_per_sec=49.3,
    )
    saved = store.upsert(profile)
    assert saved.measured_at  # provenance stamped
    loaded = store.get("orion-heretic-q4km", "J1")
    assert loaded is not None
    assert loaded.correct_capability_rate == 1.0


def test_upsert_replaces_same_key(store: ModelProfileStore):
    store.upsert(ModelProfile(id="m", task_kind="J1", correct_capability_rate=0.5))
    store.upsert(ModelProfile(id="m", task_kind="J1", correct_capability_rate=0.9))
    assert [p.correct_capability_rate for p in store.list_profiles("J1")] == [0.9]


def test_list_by_task_kind(store: ModelProfileStore):
    store.upsert(ModelProfile(id="m", task_kind="J1", correct_capability_rate=0.5))
    store.upsert(ModelProfile(id="m", task_kind="J5", correct_capability_rate=0.2))
    assert [p.task_kind for p in store.list_profiles("J5")] == ["J5"]
    assert len(store.list_profiles()) == 2


def test_routing_decisions_are_recorded_with_reasons(store: ModelProfileStore):
    decision = RoutingDecision(
        task_kind="J1",
        chosen_model="orion-heretic-q4km",
        reason="primary correct=1.00",
        alternatives=["smaller rejected: gain=0.05"],
    )
    decision_id = store.record_decision(decision)
    assert decision_id.startswith("route_")
    recent = store.recent_decisions()
    assert recent[0].task_kind == "J1"
    assert recent[0].reason == "primary correct=1.00"
    assert recent[0].alternatives == ["smaller rejected: gain=0.05"]
