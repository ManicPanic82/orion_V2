"""Reconciliation use-case tests — UNKNOWN resolution per effect class."""

from __future__ import annotations

import pytest

from orion.application.use_cases.reconcile import reconcile_record
from orion.domain.action import ActionIntent, ActionRecord, args_hash
from orion.domain.models import CapabilitySpec, Limits
from orion.shared.enums import ActionStatus, Effect, UndoPolicy

pytestmark = pytest.mark.unit


def _spec(effect: Effect) -> CapabilitySpec:
    return CapabilitySpec(
        id="cap.test",
        version="1.0.0",
        description="test",
        input_schema={},
        output_schema={},
        effects=effect,
        undo=UndoPolicy.NONE,
        limits=Limits(),
        reconcile=effect != Effect.READ_ONLY,
        entrypoint="cap:test",
    )


def _unknown_record(target: str | None = None, pre_hash: str = "before") -> ActionRecord:
    intent = ActionIntent(
        capability_id="cap.test",
        capability_version="1.0.0",
        args_hash=args_hash({"path": target or "x"}),
        args_redacted={},
        target=target,
        precondition={"sha256": pre_hash} if target else None,
        limits={},
    )
    record = ActionRecord(task_id="tsk_1", intent=intent)
    record.mark_dispatched()
    record.mark_unknown()
    assert record.status == ActionStatus.UNKNOWN
    return record


def test_read_only_reobserved():
    record, method = reconcile_record(_unknown_record(), _spec(Effect.READ_ONLY))
    assert method == "reobserve"
    assert record.status == ActionStatus.SUCCEEDED


def test_none_effect_indeterminate_never_retried():
    record, method = reconcile_record(_unknown_record("C:/tmp/x"), _spec(Effect.NONE))
    assert method == "indeterminate"
    assert record.status == ActionStatus.FAILED


def test_reconcilable_hash_changed_succeeds():
    record, method = reconcile_record(
        _unknown_record("C:/tmp/x", pre_hash="before"),
        _spec(Effect.RECONCILABLE),
        target_state=lambda p: {"sha256": "after"},
    )
    assert method == "reconcile_fn"
    assert record.status == ActionStatus.SUCCEEDED


def test_reconcilable_hash_unchanged_fails():
    record, method = reconcile_record(
        _unknown_record("C:/tmp/x", pre_hash="before"),
        _spec(Effect.RECONCILABLE),
        target_state=lambda p: {"sha256": "before"},
    )
    assert method == "reconcile_fn"
    assert record.status == ActionStatus.FAILED
