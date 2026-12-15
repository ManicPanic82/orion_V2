"""Resource governor: budgets, activity detection, graceful degradation."""

from __future__ import annotations

import time

import pytest

from orion.application.resource.manager import (
    ActivityTracker,
    DegradationMode,
    ResourceGovernor,
    ResourceLedger,
)

pytestmark = pytest.mark.unit


def test_full_when_vram_is_plentiful():
    state = ResourceGovernor(vram_probe=lambda: 6000).evaluate(3000, 8192)
    assert state.mode == DegradationMode.FULL
    assert state.num_ctx == 8192


def test_reduced_context_when_vram_is_tight():
    # 3500 - 512 reserve = 2988 < 3000 required
    state = ResourceGovernor(vram_probe=lambda: 3500).evaluate(3000, 8192)
    assert state.mode == DegradationMode.REDUCED_CONTEXT
    assert state.num_ctx == 4096
    assert "reduced" in state.reason


def test_no_model_when_vram_is_exhausted():
    state = ResourceGovernor(vram_probe=lambda: 1200).evaluate(3000, 8192)
    assert state.mode == DegradationMode.NO_MODEL
    assert state.num_ctx == 0


def test_unknown_vram_proceeds_with_configured_context():
    state = ResourceGovernor(vram_probe=lambda: None).evaluate(3000, 8192)
    assert state.mode == DegradationMode.FULL
    assert state.num_ctx == 8192
    assert "unknown" in state.reason


def test_activity_tracker_idle_and_touch():
    tracker = ActivityTracker(idle_after_s=10)
    now = time.monotonic()
    assert tracker.is_idle(now + 5) is False
    assert tracker.is_idle(now + 11) is True
    tracker.touch()
    assert tracker.is_idle() is False


def test_ledger_enforces_concurrency_budget():
    ledger = ResourceLedger()
    assert ledger.can_start()
    ledger.job_started()
    assert not ledger.can_start()
    ledger.job_finished()
    assert ledger.can_start()
