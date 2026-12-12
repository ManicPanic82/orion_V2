"""Phase feature manifest tests — RULE-A/B/C cumulative gating."""

from __future__ import annotations

import pytest

from orion.shared.phase_features import (
    PHASE_FEATURES,
    assert_capability_allowed,
    assert_nav_allowed,
    get_current_phase,
    is_release_cut,
    set_current_phase,
)

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _phase_zero():
    previous = get_current_phase()
    set_current_phase(0)
    yield
    set_current_phase(previous)


def test_capabilities_cumulative():
    for phase in range(5, 12):
        allowed = PHASE_FEATURES[phase].allowed_capabilities
        assert "file.write" in allowed
        assert "shell.exec" in allowed
        assert "test.run" in allowed


def test_mutating_gated_by_phase():
    with pytest.raises(RuntimeError):
        assert_capability_allowed("file.write")
    set_current_phase(4)
    assert_capability_allowed("file.write")
    with pytest.raises(RuntimeError):
        assert_capability_allowed("shell.exec")  # phase 5
    set_current_phase(5)
    assert_capability_allowed("shell.exec")


def test_read_only_bypasses_rule_a():
    assert_capability_allowed("workspace.inspect", read_only=True)
    assert_capability_allowed("anything.readonly", read_only=True)


def test_nav_gated_by_phase():
    with pytest.raises(RuntimeError):
        assert_nav_allowed("chat")  # phase 2
    set_current_phase(1)
    assert_nav_allowed("activity")
    with pytest.raises(RuntimeError):
        assert_nav_allowed("memory")  # phase 6
    set_current_phase(6)
    assert_nav_allowed("memory")


def test_release_cut_only_phase_5():
    assert not is_release_cut()
    set_current_phase(5)
    assert is_release_cut()
    set_current_phase(6)
    assert not is_release_cut()


def test_unknown_phase_rejected():
    with pytest.raises(ValueError):
        set_current_phase(99)
