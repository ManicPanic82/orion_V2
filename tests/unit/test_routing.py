"""Routing: pinned primary, specialist only when measured gain justifies it."""

from __future__ import annotations

import pytest

from orion.application.routing.router import ModelRouter, RoutingPolicy
from orion.domain.models import ModelProfile

pytestmark = pytest.mark.unit

PRIMARY = "orion-heretic-q4km"


def _profile(
    model: str, kind: str, correct: float, first_token: float = 500.0, tool_valid: float = 0.9
) -> ModelProfile:
    return ModelProfile(
        id=model,
        task_kind=kind,
        correct_capability_rate=correct,
        first_token_ms=first_token,
        tool_call_valid_rate=tool_valid,
        warm_tokens_per_sec=49.0,
    )


def _route(profiles: list[ModelProfile], kind: str = "J1"):
    return ModelRouter(profiles, RoutingPolicy(primary_model=PRIMARY)).route(kind)


def test_no_profiles_uses_the_configured_primary():
    decision = _route([])
    assert decision.chosen_model == PRIMARY
    assert "no measured profiles" in decision.reason


def test_primary_chosen_when_specialist_gain_is_small():
    decision = _route([_profile(PRIMARY, "J1", 0.80), _profile("smaller", "J1", 0.85, 300)])
    assert decision.chosen_model == PRIMARY
    assert "does not justify" in decision.reason
    assert any("rejected" in alternative for alternative in decision.alternatives)


def test_specialist_chosen_with_gain_and_acceptable_latency():
    decision = _route([_profile(PRIMARY, "J1", 0.70), _profile("specialist", "J1", 0.95, 800)])
    assert decision.chosen_model == "specialist"
    assert "gain=0.25" in decision.reason


def test_specialist_rejected_when_latency_is_unjustified():
    decision = _route([_profile(PRIMARY, "J1", 0.70), _profile("slow", "J1", 0.85, 30_000)])
    assert decision.chosen_model == PRIMARY


def test_unmeasured_primary_falls_back_to_best_measured():
    decision = _route([_profile("other", "J1", 0.9), _profile("worse", "J1", 0.5)])
    assert decision.chosen_model == "other"
    assert "no measured profile" in decision.reason


def test_decisions_are_per_task_kind():
    profiles = [_profile(PRIMARY, "J1", 0.9), _profile(PRIMARY, "J5", 0.2)]
    decision = _route(profiles, "J5")
    assert "correct=0.20" in decision.reason
