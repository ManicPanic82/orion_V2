"""Resource manager — CPU/RAM/VRAM budgets (ROADMAP §10.3).

Phase 7 delivers full routing/budgets; Phase 0 lays the ledger seam.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class ResourceBudgets:
    max_cpu_percent: float = 80.0
    max_ram_mb: int = 8192
    max_vram_mb: int = 5120  # headroom on the 6 GB card
    max_concurrent_jobs: int = 1
    max_context_tokens: int = 8192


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
