"""Consolidation heuristics: duplicate, contradiction, unrelated."""

from __future__ import annotations

import pytest

from orion.application.cognitive.consolidation import HeuristicConsolidator

pytestmark = pytest.mark.unit


def _compare(new: str, old: str) -> str:
    return HeuristicConsolidator().compare(new, old).relation


def test_identical_after_normalisation_is_a_duplicate():
    assert _compare("Server port is 8080.", "server PORT is 8080") == "duplicate"


def test_opposite_negation_is_a_contradiction():
    assert _compare("The cache is enabled", "The cache is not enabled") == "contradiction"


def test_different_numeric_value_is_a_contradiction():
    assert _compare("server port is 8080", "server port is 9090") == "contradiction"


def test_unrelated_statements():
    assert _compare("Lunch was pasta", "The deploy uses Jenkins") == "unrelated"


def test_empty_content_is_unrelated():
    assert _compare("", "anything at all") == "unrelated"
