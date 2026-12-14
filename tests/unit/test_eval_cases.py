"""Frozen eval case files stay well-formed and aligned with presented tools."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
CASES = ROOT / "eval_cases"


def _load(name: str) -> dict:
    return json.loads((CASES / name).read_text(encoding="utf-8"))


def test_phase3_eval_has_50_unique_cases():
    doc = _load("phase3_50_cases.json")
    cases = doc["cases"]
    assert len(cases) == 50
    ids = [case["id"] for case in cases]
    assert len(set(ids)) == 50
    presented = set(doc["tools_presented"])
    for case in cases:
        expected = case["expected_tool"]
        assert expected is None or expected in presented, case["id"]
        assert isinstance(case["prompt"], str) and case["prompt"]
        assert isinstance(case["expected_args_contains"], list)


def test_every_tool_has_at_least_one_case():
    doc = _load("phase3_50_cases.json")
    expected = {case["expected_tool"] for case in doc["cases"]}
    assert set(doc["tools_presented"]) <= expected  # every tool is exercised
    assert None in expected  # and the no-tool path too


def test_phase2_spike_b_cases_still_load():
    doc = _load("phase0_spike_b_cases.json")
    assert len(doc["cases"]) == 20
