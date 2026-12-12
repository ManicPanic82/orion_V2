"""Reconciliation use case (ROADMAP §4.7).

On restart, any action left at `dispatched` is `unknown`. The capability's
reconcile function inspects the real target. If it cannot resolve, the task
becomes `blocked` and the user is told. Unknown destructive/external actions
are never retried blindly.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from orion.domain.action import ActionRecord, Evidence
from orion.domain.models import CapabilitySpec
from orion.shared.enums import ActionStatus, Effect


def reconcile_record(
    record: ActionRecord,
    spec: CapabilitySpec,
    *,
    target_state: Callable[[str], dict[str, Any] | None] | None = None,
) -> tuple[ActionRecord, str]:
    """Inspect real target and resolve UNKNOWN → succeeded/failed/blocked.

    Returns (record, method) where method ∈ {reobserve, idempotent_rerun,
    reconcile_fn, indeterminate}.
    """
    if record.status != ActionStatus.UNKNOWN:
        return record, "not_unknown"

    intent = record.intent
    target = intent.target if intent else None

    if spec.effects == Effect.READ_ONLY:
        # Best-effort re-observe current state
        ev = Evidence(error=None)
        record.mark_reconciled(ActionStatus.SUCCEEDED, "reobserve", ev)
        return record, "reobserve"

    if (
        spec.effects == Effect.IDEMPOTENT
        and target is not None
        and target_state is None
        and Path(target).exists()
    ):
        # Safe single re-run is permitted by gateway caller; here we just verify marker
        record.mark_reconciled(ActionStatus.SUCCEEDED, "idempotent_rerun", Evidence(error=None))
        return record, "idempotent_rerun"

    if spec.effects == Effect.RECONCILABLE and target is not None:
        state = target_state(target) if target_state else None
        precondition = (intent.precondition or {}) if intent else {}
        pre_hash = precondition.get("sha256")
        post_hash = state.get("sha256") if state else None
        if state is not None:
            if post_hash and post_hash != pre_hash:
                ev = Evidence(hashes={"post_sha256": post_hash})
                record.mark_reconciled(ActionStatus.SUCCEEDED, "reconcile_fn", ev)
                return record, "reconcile_fn"
            ev = Evidence(error="target unchanged; write did not land")
            record.mark_reconciled(ActionStatus.FAILED, "reconcile_fn", ev)
            return record, "reconcile_fn"

    # NONE effect or no evidence → indeterminate (caller → task blocked)
    ev = Evidence(error="cannot determine outcome; not retried blindly")
    record.mark_reconciled(ActionStatus.FAILED, "indeterminate", ev)
    return record, "indeterminate"
