"""Phase feature manifest — enforces RULE-A / RULE-B / RULE-C at runtime.

This module is the single source of truth for what features exist in each phase.
CI tests import this and assert no early access.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final


@dataclass(frozen=True)
class PhaseFeatures:
    phase: int
    name: str
    # RULE-A: capabilities permitted from this phase onward (cumulative —
    # each phase inherits everything previous phases allowed). Read-only
    # capabilities are permitted in every phase; see assert_capability_allowed.
    allowed_capabilities: frozenset[str] = frozenset()
    # RULE-B: navigation items (cumulative).
    nav_items: frozenset[str] = frozenset()
    # RULE-C: release cut
    release_cut: bool = False

    @property
    def mutating_capabilities(self) -> frozenset[str]:
        """Backward-compatible alias: capabilities gated by RULE-A."""
        return self.allowed_capabilities


_READ_ONLY_AND_WRITES_PHASE_4: Final[frozenset[str]] = frozenset(
    {
        "file.write",
        "file.delete",
        "git.snapshot",
        "git.diff",
    }
)
_CODING_PHASE_5: Final[frozenset[str]] = frozenset(
    {
        "shell.exec",
        "test.run",
    }
)

PHASE_FEATURES: Final[dict[int, PhaseFeatures]] = {
    0: PhaseFeatures(
        phase=0,
        name="Gate & Foundation",
    ),
    1: PhaseFeatures(
        phase=1,
        name="Resident Runtime",
        nav_items=frozenset({"activity", "settings"}),
    ),
    2: PhaseFeatures(
        phase=2,
        name="Local Intelligence",
        nav_items=frozenset({"activity", "settings", "chat"}),
    ),
    3: PhaseFeatures(
        phase=3,
        name="Action Gateway + Vertical Slice",
        # workspace.inspect is read-only and allowed in every phase; listed
        # here for discoverability, NOT because phase 3 mutates anything.
        allowed_capabilities=frozenset({"workspace.inspect"}),
        nav_items=frozenset({"activity", "settings", "chat"}),
    ),
    4: PhaseFeatures(
        phase=4,
        name="Task Engine + Writes",
        allowed_capabilities=frozenset({"workspace.inspect"}) | _READ_ONLY_AND_WRITES_PHASE_4,
        nav_items=frozenset({"activity", "settings", "chat"}),
    ),
    5: PhaseFeatures(
        phase=5,
        name="Shell + Coding Jobs (R1)",
        allowed_capabilities=(
            frozenset({"workspace.inspect"}) | _READ_ONLY_AND_WRITES_PHASE_4 | _CODING_PHASE_5
        ),
        nav_items=frozenset({"activity", "settings", "chat"}),
        release_cut=True,
    ),
    6: PhaseFeatures(
        phase=6,
        name="Memory + Skills (R2)",
        allowed_capabilities=(
            frozenset({"workspace.inspect"}) | _READ_ONLY_AND_WRITES_PHASE_4 | _CODING_PHASE_5
        ),
        nav_items=frozenset({"activity", "settings", "chat", "memory"}),
    ),
    7: PhaseFeatures(
        phase=7,
        name="Adaptive Models + Resources",
        allowed_capabilities=(
            frozenset({"workspace.inspect"}) | _READ_ONLY_AND_WRITES_PHASE_4 | _CODING_PHASE_5
        ),
        nav_items=frozenset({"activity", "settings", "chat", "memory"}),
    ),
    8: PhaseFeatures(
        phase=8,
        name="Proactive Intelligence",
        allowed_capabilities=(
            frozenset({"workspace.inspect"}) | _READ_ONLY_AND_WRITES_PHASE_4 | _CODING_PHASE_5
        ),
        nav_items=frozenset({"activity", "settings", "chat", "memory"}),
    ),
    9: PhaseFeatures(
        phase=9,
        name="Self-Improvement Lab",
        allowed_capabilities=(
            frozenset({"workspace.inspect"}) | _READ_ONLY_AND_WRITES_PHASE_4 | _CODING_PHASE_5
        ),
        nav_items=frozenset({"activity", "settings", "chat", "memory"}),
    ),
    10: PhaseFeatures(
        phase=10,
        name="Voice + Visual",
        allowed_capabilities=(
            frozenset({"workspace.inspect"}) | _READ_ONLY_AND_WRITES_PHASE_4 | _CODING_PHASE_5
        ),
        nav_items=frozenset({"activity", "settings", "chat", "memory"}),
    ),
    11: PhaseFeatures(
        phase=11,
        name="Production Hardening",
        allowed_capabilities=(
            frozenset({"workspace.inspect"}) | _READ_ONLY_AND_WRITES_PHASE_4 | _CODING_PHASE_5
        ),
        nav_items=frozenset({"activity", "settings", "chat", "memory"}),
    ),
}


# ──────────────────────────────────────────────────────────────────────
# Runtime gate — called by capability registry on registration
# ──────────────────────────────────────────────────────────────────────

_CURRENT_PHASE: int = 0  # set by resident bootstrap from config/ADR


def set_current_phase(phase: int) -> None:
    global _CURRENT_PHASE
    if phase not in PHASE_FEATURES:
        raise ValueError(f"Unknown phase: {phase}")
    _CURRENT_PHASE = phase


def get_current_phase() -> int:
    return _CURRENT_PHASE


def assert_capability_allowed(capability_id: str, *, read_only: bool = False) -> None:
    """Raise if capability is not allowed in current phase (RULE-A).

    Read-only capabilities are permitted in every phase — RULE-A gates
    world-changing capabilities, not inspection.
    """
    if read_only:
        return
    allowed = PHASE_FEATURES[_CURRENT_PHASE].allowed_capabilities
    if capability_id not in allowed:
        raise RuntimeError(
            f"Capability '{capability_id}' not allowed in phase {_CURRENT_PHASE} "
            f"({PHASE_FEATURES[_CURRENT_PHASE].name}). "
            f"Allowed: {sorted(allowed)}"
        )


def assert_nav_allowed(nav_item: str) -> None:
    """Raise if navigation item is not allowed in current phase."""
    allowed = PHASE_FEATURES[_CURRENT_PHASE].nav_items
    if nav_item not in allowed:
        raise RuntimeError(
            f"Navigation item '{nav_item}' not allowed in phase {_CURRENT_PHASE} "
            f"({PHASE_FEATURES[_CURRENT_PHASE].name}). "
            f"Allowed: {sorted(allowed)}"
        )


def is_release_cut() -> bool:
    return PHASE_FEATURES[_CURRENT_PHASE].release_cut
