"""Domain errors — one exception hierarchy."""

from __future__ import annotations


class DomainError(Exception):
    """Base for all domain errors."""


class InvalidTransition(DomainError):
    """Raised when an illegal state transition is attempted."""

    pass


class BudgetExceeded(DomainError):
    """Raised when a job budget (steps, retries, time, tokens) is exhausted."""

    pass


class ReconcileIndeterminate(DomainError):
    """Raised when an UNKNOWN action cannot be reconciled."""

    def __init__(self, action_id: str, reason: str):
        self.action_id = action_id
        self.reason = reason
        super().__init__(f"Action {action_id} indeterminate: {reason}")


class VerificationFailed(DomainError):
    """Raised when a verifier reports failure."""

    pass


class CapabilityNotAllowed(DomainError):
    """Raised when a capability is not registered for the current phase."""

    pass
