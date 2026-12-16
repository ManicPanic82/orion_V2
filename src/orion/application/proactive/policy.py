"""Proactive initiative policy (Phase 8, ROADMAP §9).

All monitors are OFF by default. An initiative is only allowed when the user
enabled proactive work AND its category, it is not quiet hours, the hourly
and daily budgets have room, and the same fingerprint was not proposed within
the dedup window. An event storm therefore yields bounded work: repeated
proposals collapse on dedup and the budgets cap the rest.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime, time, timedelta


@dataclass(frozen=True)
class QuietHours:
    start: str = "22:00"
    end: str = "07:00"

    def contains(self, moment: datetime) -> bool:
        start = time.fromisoformat(self.start)
        end = time.fromisoformat(self.end)
        current = moment.time()
        if start <= end:
            return start <= current < end
        return current >= start or current < end  # wraps midnight


@dataclass(frozen=True)
class ProactivePolicy:
    enabled: bool = False
    categories: frozenset[str] = frozenset()
    max_per_hour: int = 2
    max_per_day: int = 10
    dedup_window_s: int = 3600
    quiet_hours: QuietHours | None = None


@dataclass(frozen=True)
class Initiative:
    category: str
    subject: str
    title: str
    fingerprint: str = ""


@dataclass(frozen=True)
class InitiativeRecord:
    fingerprint: str
    category: str
    created_at: datetime


@dataclass(frozen=True)
class Decision:
    allowed: bool
    reason: str


@dataclass
class ProactiveGovernor:
    policy: ProactivePolicy
    history: list[InitiativeRecord] = field(default_factory=list)
    now: Callable[[], datetime] = field(default_factory=lambda: lambda: datetime.now(UTC))

    def evaluate(self, initiative: Initiative) -> Decision:
        if not self.policy.enabled:
            return Decision(False, "proactive is disabled")
        if initiative.category not in self.policy.categories:
            return Decision(False, f"category {initiative.category!r} is not enabled")
        moment = self.now()
        if self.policy.quiet_hours is not None and self.policy.quiet_hours.contains(moment):
            return Decision(False, "quiet hours")

        hour_ago = moment - timedelta(hours=1)
        day_ago = moment - timedelta(days=1)
        last_hour = sum(1 for record in self.history if record.created_at >= hour_ago)
        if last_hour >= self.policy.max_per_hour:
            return Decision(
                False, f"hourly budget reached ({last_hour}/{self.policy.max_per_hour})"
            )
        today = sum(1 for record in self.history if record.created_at >= day_ago)
        if today >= self.policy.max_per_day:
            return Decision(False, f"daily budget reached ({today}/{self.policy.max_per_day})")

        fingerprint = initiative.fingerprint or f"{initiative.category}:{initiative.subject}"
        window_start = moment - timedelta(seconds=self.policy.dedup_window_s)
        if any(
            record.fingerprint == fingerprint and record.created_at >= window_start
            for record in self.history
        ):
            return Decision(False, f"duplicate within {self.policy.dedup_window_s}s")
        return Decision(True, "within budget")

    def record(self, initiative: Initiative) -> InitiativeRecord:
        record = InitiativeRecord(
            fingerprint=initiative.fingerprint or f"{initiative.category}:{initiative.subject}",
            category=initiative.category,
            created_at=self.now(),
        )
        self.history.append(record)
        return record


def load_history(records: Iterable[InitiativeRecord]) -> list[InitiativeRecord]:
    return list(records)
