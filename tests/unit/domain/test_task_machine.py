"""Exhaustive transition-table tests (ROADMAP §4.6)."""

from __future__ import annotations

import pytest

from orion.domain.task_machine import TRANSITIONS, InvalidTransition, transition
from orion.shared.enums import TaskState

pytestmark = pytest.mark.unit

TERMINAL = {
    TaskState.COMPLETED,
    TaskState.COMPLETED_UNVERIFIED,
    TaskState.PARTIALLY_COMPLETED,
    TaskState.FAILED,
    TaskState.CANCELLED,
}


def test_transition_table_complete():
    assert set(TRANSITIONS.keys()) == set(TaskState.__members__.values())
    for s in TERMINAL:
        assert TRANSITIONS[s] == frozenset()


def test_every_transition_accepted():
    for frm, targets in TRANSITIONS.items():
        for tgt in targets:
            assert transition(frm, "x", to_state=tgt) == tgt


def test_illegal_transition_rejected():
    with pytest.raises(InvalidTransition):
        transition(TaskState.COMPLETED, "x", to_state=TaskState.RUNNING)
    with pytest.raises(InvalidTransition):
        transition(TaskState.PROPOSED, "x", to_state=TaskState.RUNNING)


def test_running_cannot_complete_directly():
    # Must go through verifying (verifier locked at planning)
    with pytest.raises(InvalidTransition):
        transition(TaskState.RUNNING, "x", to_state=TaskState.COMPLETED)


def test_terminal_states_immutable():
    for s in TERMINAL:
        assert s.is_terminal
        assert not TRANSITIONS[s]
