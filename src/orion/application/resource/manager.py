"""Resource governor - budgets, activity detection and graceful degradation.

VRAM is sampled through an injected probe (infrastructure/model/vram.py in
production, a lambda in tests). The governor never crashes on a missing
probe: with unknown VRAM it proceeds with the configured context and says so.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import StrEnum


@dataclass
class ResourceBudgets:
    max_cpu_percent: float = 80.0
    max_ram_mb: int = 8192
    max_vram_mb: int = 5120  # headroom on the 6 GB card
    max_concurrent_jobs: int = 1
    max_context_tokens: int = 8192


class DegradationMode(StrEnum):
    FULL = "full"
    REDUCED_CONTEXT = "reduced_context"
    NO_MODEL = "no_model"


@dataclass(frozen=True)
class ResourceState:
    mode: DegradationMode
    num_ctx: int
    free_vram_mb: int | None
    reason: str


@dataclass
class ResourceGovernor:
    budgets: ResourceBudgets = field(default_factory=ResourceBudgets)
    vram_probe: Callable[[], int | None] = lambda: None
    vram_reserve_mb: int = 512
    minimum_usable_mb: int = 1024

    def evaluate(self, required_vram_mb: int, desired_ctx: int) -> ResourceState:
        free = self.vram_probe()
        if free is None:
            return ResourceState(
                DegradationMode.FULL,
                desired_ctx,
                None,
                "VRAM unknown; proceeding with the configured context",
            )
        usable = free - self.vram_reserve_mb
        if usable < self.minimum_usable_mb:
            return ResourceState(
                DegradationMode.NO_MODEL,
                0,
                free,
                f"only {free} MB free - not enough to load a model safely",
            )
        if usable < required_vram_mb:
            reduced = max(2048, desired_ctx // 2)
            return ResourceState(
                DegradationMode.REDUCED_CONTEXT,
                reduced,
                free,
                f"{free} MB free < {required_vram_mb} MB required; context reduced to {reduced}",
            )
        return ResourceState(
            DegradationMode.FULL,
            desired_ctx,
            free,
            f"{free} MB free >= {required_vram_mb} MB required",
        )


@dataclass
class ActivityTracker:
    """Distinguishes active work from idle so resources can be released."""

    idle_after_s: float = 60.0
    last_activity: float = field(default_factory=time.monotonic)

    def touch(self) -> None:
        self.last_activity = time.monotonic()

    def is_idle(self, now: float | None = None) -> bool:
        return (
            (now if now is not None else time.monotonic()) - self.last_activity
        ) >= self.idle_after_s


@dataclass
class ResourceLedger:
    budgets: ResourceBudgets = field(default_factory=ResourceBudgets)
    _active_jobs: int = 0

    def can_start(self) -> bool:
        return self._active_jobs < self.budgets.max_concurrent_jobs

    def job_started(self) -> None:
        self._active_jobs += 1

    def job_finished(self) -> None:
        self._active_jobs = max(0, self._active_jobs - 1)

    @property
    def active_jobs(self) -> int:
        return self._active_jobs
