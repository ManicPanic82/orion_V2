"""Task state machine — ROADMAP §4.6 transition table.

The ONLY allowed transitions. Any other raises InvalidTransition.
Terminal states are immutable; retry creates a NEW linked task.
"""

from __future__ import annotations

from typing import Final

from orion.shared.enums import TaskState

# ──────────────────────────────────────────────────────────────────────
# Transition table — verbatim from ROADMAP §4.6
# ──────────────────────────────────────────────────────────────────────

TRANSITIONS: Final[dict[TaskState, frozenset[TaskState]]] = {
    TaskState.PROPOSED: frozenset({TaskState.ACCEPTED, TaskState.CANCELLED}),
    TaskState.ACCEPTED: frozenset({TaskState.PLANNING, TaskState.CANCELLED}),
    TaskState.PLANNING: frozenset(
        {
            TaskState.READY,
            TaskState.WAITING_FOR_INPUT,
            TaskState.BLOCKED,
            TaskState.FAILED,
            TaskState.CANCELLED,
        }
    ),
    TaskState.READY: frozenset({TaskState.RUNNING, TaskState.PAUSED, TaskState.CANCELLED}),
    TaskState.RUNNING: frozenset(
        {
            TaskState.VERIFYING,
            TaskState.WAITING_FOR_INPUT,
            TaskState.PAUSED,
            TaskState.RETRYING,
            TaskState.BLOCKED,
            TaskState.FAILED,
            TaskState.CANCELLED,
        }
    ),
    TaskState.VERIFYING: frozenset(
        {
            TaskState.COMPLETED,
            TaskState.COMPLETED_UNVERIFIED,
            TaskState.PARTIALLY_COMPLETED,
            TaskState.RETRYING,
            TaskState.FAILED,
        }
    ),
    TaskState.WAITING_FOR_INPUT: frozenset(
        {
            TaskState.READY,
            TaskState.BLOCKED,
            TaskState.CANCELLED,
        }
    ),
    TaskState.PAUSED: frozenset({TaskState.READY, TaskState.CANCELLED}),
    TaskState.RETRYING: frozenset({TaskState.READY, TaskState.FAILED, TaskState.CANCELLED}),
    TaskState.BLOCKED: frozenset({TaskState.PLANNING, TaskState.READY, TaskState.CANCELLED}),
    # Terminal states — no transitions allowed
    TaskState.COMPLETED: frozenset(),
    TaskState.COMPLETED_UNVERIFIED: frozenset(),
    TaskState.PARTIALLY_COMPLETED: frozenset(),
    TaskState.FAILED: frozenset(),
    TaskState.CANCELLED: frozenset(),
}


class InvalidTransition(Exception):
    """Raised when an illegal state transition is attempted."""

    def __init__(self, from_state: TaskState, to_state: TaskState, trigger: str):
        self.from_state = from_state
        self.to_state = to_state
        self.trigger = trigger
        super().__init__(
            f"Invalid transition: {from_state.value} --{trigger}--> {to_state.value}. "
            f"Allowed: {[s.value for s in TRANSITIONS.get(from_state, frozenset())]}"
        )


def transition(
    current: TaskState,
    trigger: str,
    *,
    to_state: TaskState | None = None,
) -> TaskState:
    """Validate and return the next state.

    If to_state is provided, validates the explicit transition.
    If to_state is None, infers from trigger (see TRIGGER_MAP).
    """
    # Infer target state from trigger if not provided
    if to_state is None:
        to_state = _trigger_to_state(trigger, current)

    allowed = TRANSITIONS.get(current, frozenset())
    if to_state not in allowed:
        raise InvalidTransition(current, to_state, trigger)

    return to_state


# ──────────────────────────────────────────────────────────────────────
# Trigger → target state mapping (for convenience)
# ──────────────────────────────────────────────────────────────────────

TRIGGER_MAP: dict[str, TaskState] = {
    "accept": TaskState.ACCEPTED,
    "cancel": TaskState.CANCELLED,
    "start_planning": TaskState.PLANNING,
    "plan_ready": TaskState.READY,
    "need_input": TaskState.WAITING_FOR_INPUT,
    "block": TaskState.BLOCKED,
    "fail": TaskState.FAILED,
    "start": TaskState.RUNNING,
    "pause": TaskState.PAUSED,
    "verify": TaskState.VERIFYING,
    "complete_verified": TaskState.COMPLETED,
    "complete_unverified": TaskState.COMPLETED_UNVERIFIED,
    "complete_partial": TaskState.PARTIALLY_COMPLETED,
    "retry": TaskState.RETRYING,
    "resume": TaskState.READY,
    "replan": TaskState.PLANNING,
}


def _trigger_to_state(trigger: str, current: TaskState) -> TaskState:
    if trigger in TRIGGER_MAP:
        return TRIGGER_MAP[trigger]
    raise ValueError(f"Unknown trigger '{trigger}' from state {current.value}")


def is_terminal(state: TaskState) -> bool:
    return state in {
        TaskState.COMPLETED,
        TaskState.COMPLETED_UNVERIFIED,
        TaskState.PARTIALLY_COMPLETED,
        TaskState.FAILED,
        TaskState.CANCELLED,
    }


def can_retry(state: TaskState) -> bool:
    return state in {TaskState.FAILED, TaskState.BLOCKED, TaskState.CANCELLED}
