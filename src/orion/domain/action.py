"""Action record — ROADMAP §4.7.

Commit intended → dispatched → succeeded/failed.
On restart, any DISPATCHED becomes UNKNOWN (reconciliation).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from orion.shared.enums import ActionStatus
from orion.shared.ids import new_action_id


@dataclass
class ActionIntent:
    """Immutable intent committed before dispatch."""

    capability_id: str
    capability_version: str
    args_hash: str  # sha256(canonical_json(arguments))
    args_redacted: dict[str, Any]  # arguments with secrets removed
    target: str | None  # resolved real path
    precondition: dict[str, Any] | None  # e.g. {"path": "...", "sha256": "..."}
    limits: dict[str, Any]
    job_id: str | None = None


@dataclass
class Evidence:
    """Observed evidence committed after dispatch."""

    exit_code: int | None = None
    hashes: dict[str, str] = field(default_factory=dict)
    counts: dict[str, int] = field(default_factory=dict)
    artifact_id: str | None = None  # spilled output reference
    postcondition: dict[str, Any] | None = None
    stdout_len: int = 0
    stderr_len: int = 0
    duration_ms: int = 0
    error: str | None = None


@dataclass
class ActionRecord:
    """Full action lifecycle — persisted in SQLite."""

    id: str = field(default_factory=new_action_id)
    task_id: str = ""
    intent: ActionIntent | None = None
    status: ActionStatus = ActionStatus.INTENDED
    evidence: Evidence | None = None
    snapshot_id: str | None = None
    reconcile_method: str | None = (
        None  # reobserve | idempotent_rerun | reconcile_fn | indeterminate
    )
    reconciled_from: str | None = None  # previous UNKNOWN id if reconciled
    created_at: str = ""
    updated_at: str = ""

    def mark_dispatched(self) -> None:
        if self.status != ActionStatus.INTENDED:
            raise RuntimeError(f"Cannot dispatch from {self.status.value}")
        self.status = ActionStatus.DISPATCHED

    def mark_succeeded(self, evidence: Evidence) -> None:
        if self.status not in (ActionStatus.DISPATCHED, ActionStatus.INTENDED):
            raise RuntimeError(f"Cannot succeed from {self.status.value}")
        self.status = ActionStatus.SUCCEEDED
        self.evidence = evidence

    def mark_failed(self, evidence: Evidence) -> None:
        if self.status not in (ActionStatus.DISPATCHED, ActionStatus.INTENDED):
            raise RuntimeError(f"Cannot fail from {self.status.value}")
        self.status = ActionStatus.FAILED
        self.evidence = evidence

    def mark_unknown(self) -> None:
        """On restart reconciliation: DISPATCHED → UNKNOWN."""
        if self.status == ActionStatus.DISPATCHED:
            self.status = ActionStatus.UNKNOWN

    def mark_reconciled(
        self, new_status: ActionStatus, method: str, evidence: Evidence | None = None
    ) -> None:
        """Resolved UNKNOWN after inspection — never blind retry for NONE effects."""
        if self.status != ActionStatus.UNKNOWN:
            raise RuntimeError(f"Cannot reconcile from {self.status.value}")
        self.status = new_status
        self.reconcile_method = method
        if evidence is not None:
            self.evidence = evidence


def args_hash(args: dict[str, Any]) -> str:
    """Compute sha256 of canonical JSON args (sorted keys, compact)."""
    import hashlib
    import json

    canonical = json.dumps(args, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()
