"""Shared enums — single source of truth for wire + domain."""

from __future__ import annotations

from enum import StrEnum


class TaskState(StrEnum):
    """Persisted task lifecycle — matches ROADMAP §4.6 exactly.

    Any transition not in TRANSITIONS (domain/task_machine.py) is rejected.
    """

    PROPOSED = "proposed"
    ACCEPTED = "accepted"
    PLANNING = "planning"
    READY = "ready"
    RUNNING = "running"
    VERIFYING = "verifying"
    WAITING_FOR_INPUT = "waiting_for_input"
    PAUSED = "paused"
    RETRYING = "retrying"
    BLOCKED = "blocked"
    COMPLETED = "completed"
    COMPLETED_UNVERIFIED = "completed_unverified"
    PARTIALLY_COMPLETED = "partially_completed"
    FAILED = "failed"
    CANCELLED = "cancelled"

    @property
    def is_terminal(self) -> bool:
        return self in (
            TaskState.COMPLETED,
            TaskState.COMPLETED_UNVERIFIED,
            TaskState.PARTIALLY_COMPLETED,
            TaskState.FAILED,
            TaskState.CANCELLED,
        )

    @property
    def is_active(self) -> bool:
        return self in (
            TaskState.RUNNING,
            TaskState.VERIFYING,
            TaskState.RETRYING,
        )

    @property
    def display_glyph(self) -> str:
        return TASK_STATE_GLYPHS[self]


class ActionStatus(StrEnum):
    """Action record lifecycle — ROADMAP §4.7."""

    INTENDED = "intended"
    DISPATCHED = "dispatched"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    UNKNOWN = "unknown"  # on restart, any DISPATCHED becomes UNKNOWN


class Effect(StrEnum):
    """Declared capability effects — determines reconciliation behaviour."""

    READ_ONLY = "read_only"
    IDEMPOTENT = "idempotent"
    RECONCILABLE = "reconcilable"
    NONE = "none"  # destructive / external / side-effects


class UndoPolicy(StrEnum):
    """What undo support the capability provides."""

    NONE = "none"
    SNAPSHOT = "snapshot"  # file pre-image kept for atomic restore
    GIT_STATE = "git_state"  # repo HEAD + dirty diff + untracked recorded


class VerificationLevel(StrEnum):
    """Evidence tier — ROADMAP §6.4."""

    DETERMINISTIC = "deterministic"  # host code checks hash, exit code, schema, counts
    USER_CONFIRMED = "user_confirmed"  # user accepts the result
    MODEL_REVIEWED = "model_reviewed"  # separate eval pass agrees
    NONE = "none"  # model says it's done — NEVER a completion


class MemoryKind(StrEnum):
    """The five memory types (ROADMAP §7)."""

    WORKING = "working"
    EPISODIC = "episodic"
    SEMANTIC = "semantic"
    PROCEDURAL = "procedural"
    PROJECT = "project"


class SourceLabel(StrEnum):
    """Origin of a context record — ROADMAP §7.2."""

    USER = "user"
    LOCAL_FILE = "local_file"
    WEB = "web"
    TOOL_OUTPUT = "tool_output"
    HOST = "host"


# ──────────────────────────────────────────────────────────────────────
# Display glyphs — NEVER colour-only; always glyph + word
# ──────────────────────────────────────────────────────────────────────

TASK_STATE_GLYPHS: dict[TaskState, str] = {
    TaskState.PROPOSED: "○",
    TaskState.ACCEPTED: "○",
    TaskState.PLANNING: "○",
    TaskState.READY: "○",
    TaskState.RUNNING: "●",
    TaskState.VERIFYING: "●",
    TaskState.WAITING_FOR_INPUT: "?",
    TaskState.PAUSED: "Ⅱ",
    TaskState.RETRYING: "⟳",
    TaskState.BLOCKED: "⊘",
    TaskState.COMPLETED: "✓",
    TaskState.COMPLETED_UNVERIFIED: "◐",
    TaskState.PARTIALLY_COMPLETED: "◑",
    TaskState.FAILED: "✕",
    TaskState.CANCELLED: "⌦",
}

# UI status vocabulary (exact strings from UI contract)
STATUS_STRINGS: dict[TaskState, str] = {
    TaskState.PROPOSED: "planned",
    TaskState.ACCEPTED: "planned",
    TaskState.PLANNING: "planned",
    TaskState.READY: "planned",
    TaskState.RUNNING: "running",
    TaskState.VERIFYING: "running",
    TaskState.WAITING_FOR_INPUT: "needs input",
    TaskState.PAUSED: "paused",
    TaskState.RETRYING: "running",
    TaskState.BLOCKED: "blocked",
    TaskState.COMPLETED: "completed (verified)",
    TaskState.COMPLETED_UNVERIFIED: "completed (unverified)",
    TaskState.PARTIALLY_COMPLETED: "partially completed",
    TaskState.FAILED: "failed",
    TaskState.CANCELLED: "cancelled",
}
