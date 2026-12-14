"""Action Gateway — the SINGLE world-changing dispatch point (ROADMAP §4.7, §5.3).

Protocol per dispatch:
  1. validate args against input_schema; resolve real paths
  2. commit `intended` (capability, version, args_hash, target, precondition)
  3. check stop flag + budgets; blocked → cancel before dispatch
  4. snapshot BEFORE dispatch when UndoPolicy.SNAPSHOT
  5. commit `dispatched` immediately before the call
  6. invoke via WorkerRunner (timeout/output/cancellation); collect evidence
  7. commit `succeeded`/`failed` with observed evidence + postcondition

The gateway NEVER asks permission — it records, dispatches, reconciles.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from orion.application.gateway.schema_check import validate_arguments
from orion.domain.action import ActionIntent, ActionRecord, Evidence, args_hash
from orion.domain.models import CapabilitySpec
from orion.shared.enums import ActionStatus, Effect, UndoPolicy
from orion.shared.phase_features import assert_capability_allowed


@dataclass(frozen=True)
class DispatchResult:
    success: bool
    record_id: str
    status: ActionStatus
    effect: str
    evidence: Evidence | None = None
    # Untrusted worker report (JSON parsed from the worker); verifiers must
    # check it against the real target before anything is marked completed.
    output: dict[str, Any] | None = None


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


class ActionGateway:
    """Single dispatch point — every world-changing call goes through here.

    Args:
        registry: capability_id → CapabilitySpec
        persist_intent / persist_dispatched / persist_outcome callbacks
          (written by resident to SQLite UserUnitOfWork; default no-ops for
          Phase 0 spikes/tests)
        stop_flag: callable returning True when Stop is in force
        snapshot_before: callable(path, preimage) -> snapshot_id
        runner: callable(entrypoint, args) -> evidence-ing WorkerResult
    """

    def __init__(
        self,
        registry: dict[str, CapabilitySpec],
        *,
        persist_intent: Callable[[ActionRecord], None] | None = None,
        persist_dispatched: Callable[[ActionRecord], None] | None = None,
        persist_outcome: Callable[[ActionRecord], None] | None = None,
        stop_flag: Callable[[], bool] | None = None,
        snapshot_before: Callable[[Path, str], str] | None = None,
        runner: Callable[..., Any] | None = None,
    ) -> None:
        self._registry = registry
        self._persist_intent = persist_intent or (lambda r: None)
        self._persist_dispatched = persist_dispatched or (lambda r: None)
        self._persist_outcome = persist_outcome or (lambda r: None)
        self._is_stopped = stop_flag or (lambda: False)
        self._snapshot_before = snapshot_before
        self._runner = runner

    def dispatch(
        self,
        task_id: str,
        capability_id: str,
        args: dict[str, Any],
        *,
        target: str | None = None,
        job_id: str | None = None,
    ) -> DispatchResult:
        spec = self._registry.get(capability_id)
        if spec is None:
            raise KeyError(f"Unknown capability: {capability_id}")
        # 1. validate args against input_schema before anything is persisted
        validate_arguments(spec.input_schema, args)
        # RULE-A: mutating capabilities only when the phase allows them;
        # read-only inspection is permitted in every phase.
        assert_capability_allowed(capability_id, read_only=spec.effects == Effect.READ_ONLY)

        real_target = target
        if target is not None:
            real_target = str(Path(target).resolve())

        intent = ActionIntent(
            capability_id=capability_id,
            capability_version=spec.version,
            args_hash=args_hash(args),
            args_redacted=_redact(args),
            target=real_target,
            precondition=_precondition(real_target),
            limits={
                "timeout_ms": spec.limits.timeout_ms,
                "max_output_bytes": spec.limits.max_output_bytes,
            },
            job_id=job_id,
        )
        record = ActionRecord(task_id=task_id, intent=intent, status=ActionStatus.INTENDED)
        self._persist_intent(record)

        # Stop check — before dispatch, never after
        if self._is_stopped():
            ev = Evidence(error="Stopped before dispatch", exit_code=-1)
            record.mark_failed(ev)
            self._persist_outcome(record)
            return DispatchResult(
                success=False,
                record_id=record.id,
                status=record.status,
                effect=spec.effects.value,
                evidence=ev,
            )

        # Snapshot before dispatch (SNAPSHOT undo policy)
        if spec.undo == UndoPolicy.SNAPSHOT and real_target and self._snapshot_before is not None:
            record.snapshot_id = self._snapshot_before(
                Path(real_target),
                (intent.precondition or {}).get("sha256", ""),
            )

        record.mark_dispatched()
        self._persist_dispatched(record)

        if self._runner is None:
            ev = Evidence(error="No worker runner configured (Phase 0 spike)", exit_code=-2)
            record.mark_failed(ev)
            self._persist_outcome(record)
            return DispatchResult(
                success=False,
                record_id=record.id,
                status=record.status,
                effect=spec.effects.value,
                evidence=ev,
            )

        # The capability's declared limits bound the worker (timeout, output).
        result = self._runner(spec.entrypoint, args, spec.limits)
        evidence = Evidence(
            exit_code=getattr(result, "exit_code", 0),
            artifact_id=getattr(result, "artifact_id", None),
            stdout_len=len(getattr(result, "stdout", "")),
            stderr_len=len(getattr(result, "stderr", "")),
            duration_ms=getattr(result, "duration_ms", 0),
            error=getattr(result, "error", None),
        )
        # Postcondition: file hash after write
        if real_target and Path(real_target).exists():
            with suppress(OSError):
                evidence.hashes["post_sha256"] = _sha256_file(Path(real_target))

        if getattr(result, "success", False):
            record.mark_succeeded(evidence)
        else:
            record.mark_failed(evidence)
        self._persist_outcome(record)
        return DispatchResult(
            success=record.status == ActionStatus.SUCCEEDED,
            record_id=record.id,
            status=record.status,
            effect=spec.effects.value,
            evidence=record.evidence,
            output=getattr(result, "parsed", None),
        )

    def reconcile_unknown(
        self,
        record: ActionRecord,
        spec: CapabilitySpec,
        inspector: Callable[[ActionRecord], tuple[str, Evidence | None]],
    ) -> ActionRecord:
        """Resolve UNKNOWN actions per ROADMAP §4.7 table. Never blind-retries NONE."""
        if record.status != ActionStatus.UNKNOWN:
            return record
        if spec.effects == Effect.NONE:
            # Destructive/external: inspect only → blocked if indeterminate
            method, ev = inspector(record)
            if method == "indeterminate":
                record.mark_reconciled(ActionStatus.FAILED, "indeterminate", ev)
            else:
                record.mark_reconciled(
                    ActionStatus.SUCCEEDED if method == "reobserve" else ActionStatus.FAILED,
                    method,
                    ev,
                )
            return record
        method, ev = inspector(record)
        if method == "reobserve" or method == "idempotent_rerun":
            record.mark_reconciled(ActionStatus.SUCCEEDED, method, ev)
        elif method == "reconcile_fn":
            ok = ev is not None and ev.error is None
            record.mark_reconciled(
                ActionStatus.SUCCEEDED if ok else ActionStatus.FAILED, method, ev
            )
        else:
            record.mark_reconciled(ActionStatus.FAILED, "indeterminate", ev)
        return record


def _redact(args: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in args.items():
        lk = k.lower()
        if any(s in lk for s in ("secret", "password", "token", "key", "credential")):
            out[k] = "<redacted>"
        else:
            out[k] = v
    return out


def _precondition(target: str | None) -> dict[str, Any] | None:
    if target is None:
        return None
    p = Path(target)
    if p.is_file():
        try:
            return {"path": str(p), "sha256": _sha256_file(p)}
        except OSError:
            return {"path": str(p)}
    return {"path": str(p)}
