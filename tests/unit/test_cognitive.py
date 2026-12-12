"""Cognitive repair + planner parsing tests (ROADMAP §6.3)."""

from __future__ import annotations

import pytest

from orion.application.cognitive.planner import parse_plan
from orion.application.cognitive.repair import repair_once

pytestmark = pytest.mark.unit


def test_repair_once_accepts_first_valid():
    calls = {"n": 0}

    def produce() -> dict:
        calls["n"] += 1
        return {"steps": []}

    out = repair_once(produce, lambda v: "steps" in v)
    assert out == {"steps": []}
    assert calls["n"] == 1


def test_repair_once_allows_exactly_one_repair():
    calls = {"n": 0}

    def produce() -> dict:
        calls["n"] += 1
        return {"bad": True} if calls["n"] == 1 else {"steps": [{"title": "x"}]}

    out = repair_once(produce, lambda v: "steps" in v)
    assert out == {"steps": [{"title": "x"}]}
    assert calls["n"] == 2


def test_repair_once_fails_closed_after_one_repair():
    calls = {"n": 0}

    def produce() -> dict:
        calls["n"] += 1
        return {"bad": True}

    with pytest.raises(ValueError, match="one repair"):
        repair_once(produce, lambda v: "steps" in v)
    assert calls["n"] == 2  # initial + exactly one repair, never more


def test_parse_plan_binds_verifiers():
    plan = parse_plan(
        {
            "steps": [
                {"title": "inspect", "verifier_id": "file_list_counts"},
                {"title": "write report"},
            ]
        },
        "obj_1",
    )
    assert plan.objective_id == "obj_1"
    assert len(plan.steps) == 2
    assert plan.verifier_binding == {"0": "file_list_counts"}
