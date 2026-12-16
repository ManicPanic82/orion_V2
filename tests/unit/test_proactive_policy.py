"""Proactive policy: opt-in, quiet hours, budgets and dedup bound the work."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from orion.application.proactive.policy import (
    Initiative,
    InitiativeRecord,
    ProactiveGovernor,
    ProactivePolicy,
    QuietHours,
)

pytestmark = pytest.mark.unit

NOW = datetime(2026, 12, 16, 12, 0, 0, tzinfo=UTC)


def _governor(**overrides) -> ProactiveGovernor:
    history = overrides.pop("history", [])
    defaults = {
        "enabled": True,
        "categories": frozenset({"insight"}),
        "max_per_hour": 2,
        "max_per_day": 5,
        "dedup_window_s": 3600,
    }
    defaults.update(overrides)
    return ProactiveGovernor(ProactivePolicy(**defaults), history=history, now=lambda: NOW)


def _initiative(subject: str = "build is slow", category: str = "insight") -> Initiative:
    return Initiative(category=category, subject=subject, title="Suggestion")


def test_disabled_by_default():
    governor = ProactiveGovernor(ProactivePolicy(), now=lambda: NOW)
    assert governor.evaluate(_initiative()).allowed is False
    assert "disabled" in governor.evaluate(_initiative()).reason


def test_category_must_be_enabled():
    decision = _governor().evaluate(_initiative(category="reminder"))
    assert decision.allowed is False
    assert "not enabled" in decision.reason


def test_quiet_hours_suppress_initiatives():
    governor = _governor(quiet_hours=QuietHours("22:00", "07:00"))
    night = datetime(2026, 12, 16, 23, 30, tzinfo=UTC)
    governor.now = lambda: night
    assert governor.evaluate(_initiative()).allowed is False
    day = datetime(2026, 12, 16, 9, 0, tzinfo=UTC)
    governor.now = lambda: day
    assert governor.evaluate(_initiative()).allowed is True


def test_quiet_hours_wraps_midnight():
    hours = QuietHours("22:00", "07:00")
    assert hours.contains(datetime(2026, 12, 16, 23, 0)) is True
    assert hours.contains(datetime(2026, 12, 16, 6, 59)) is True
    assert hours.contains(datetime(2026, 12, 16, 7, 0)) is False
    assert hours.contains(datetime(2026, 12, 16, 12, 0)) is False


def test_hourly_budget_bounds_an_event_storm():
    governor = _governor()
    allowed = 0
    for index in range(50):
        initiative = Initiative("insight", f"subject {index}", "Suggestion", f"fp-{index}")
        if governor.evaluate(initiative).allowed:
            governor.record(initiative)
            allowed += 1
    assert allowed == 2  # max_per_hour
    assert "hourly budget" in governor.evaluate(_initiative("new")).reason


def test_daily_budget_applies_after_the_hour():
    history = [
        InitiativeRecord(f"fp-{i}", "insight", NOW - timedelta(minutes=90)) for i in range(5)
    ]
    governor = _governor(history=history)
    decision = governor.evaluate(_initiative())
    assert decision.allowed is False
    assert "daily budget" in decision.reason


def test_dedup_within_window():
    history = [InitiativeRecord("insight:build is slow", "insight", NOW - timedelta(minutes=10))]
    governor = _governor(history=history)
    decision = governor.evaluate(_initiative("build is slow"))
    assert decision.allowed is False
    assert "duplicate" in decision.reason
    # A different subject is fine.
    assert governor.evaluate(_initiative("disk is filling")).allowed is True


def test_dedup_window_expires():
    history = [InitiativeRecord("insight:build is slow", "insight", NOW - timedelta(hours=2))]
    governor = _governor(history=history)
    assert governor.evaluate(_initiative("build is slow")).allowed is True
