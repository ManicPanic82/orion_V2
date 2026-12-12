"""Scheduler + event bus — durable events, timers, priorities (ROADMAP §4.2)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from orion.domain.models import DomainEvent


@dataclass
class ScheduledJob:
    job_id: str
    run_at: float  # epoch seconds
    priority: int = 5  # lower = sooner


class Scheduler:
    def __init__(self) -> None:
        self._jobs: list[ScheduledJob] = []

    def schedule(self, job_id: str, run_at: float, priority: int = 5) -> ScheduledJob:
        job = ScheduledJob(job_id=job_id, run_at=run_at, priority=priority)
        self._jobs.append(job)
        self._jobs.sort(key=lambda j: (j.run_at, j.priority))
        return job

    def due(self, now: float) -> list[ScheduledJob]:
        ready = [j for j in self._jobs if j.run_at <= now]
        self._jobs = [j for j in self._jobs if j.run_at > now]
        return ready

    def cancel(self, job_id: str) -> bool:
        before = len(self._jobs)
        self._jobs = [j for j in self._jobs if j.job_id != job_id]
        return len(self._jobs) != before

    @property
    def pending(self) -> int:
        return len(self._jobs)


class EventBus:
    """In-process fan-out; persistence to the outbox table is the store's job."""

    def __init__(self) -> None:
        self._subs: list[Callable[[DomainEvent], None]] = []

    def subscribe(self, fn: Callable[[DomainEvent], None]) -> None:
        self._subs.append(fn)

    def publish(self, event: DomainEvent) -> None:
        for fn in self._subs:
            fn(event)
