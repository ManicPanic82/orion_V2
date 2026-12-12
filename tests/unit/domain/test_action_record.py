"""Action record lifecycle tests (ROADMAP §4.7)."""

from __future__ import annotations

import pytest

from orion.domain.action import ActionIntent, ActionRecord, Evidence, args_hash
from orion.shared.enums import ActionStatus

pytestmark = pytest.mark.unit


def _record() -> ActionRecord:
    intent = ActionIntent(
        capability_id="file.write",
        capability_version="1.0.0",
        args_hash=args_hash({"path": "a.txt", "content": "hello"}),
        args_redacted={"path": "a.txt"},
        target="C:\\tmp\\a.txt",
        precondition={"sha256": "abc123"},
        limits={"timeout_ms": 5000},
    )
    return ActionRecord(task_id="tsk_1", intent=intent)


def test_args_hash_canonical():
    a = args_hash({"b": 2, "a": 1})
    b = args_hash({"a": 1, "b": 2})
    assert a == b
    assert len(a) == 64


def test_full_lifecycle():
    r = _record()
    assert r.status == ActionStatus.INTENDED
    r.mark_dispatched()
    assert r.status == ActionStatus.DISPATCHED
    r.mark_succeeded(Evidence(exit_code=0))
    assert r.status == ActionStatus.SUCCEEDED


def test_dispatched_becomes_unknown():
    r = _record()
    r.mark_dispatched()
    r.mark_unknown()
    assert r.status == ActionStatus.UNKNOWN


def test_illegal_reconcile_rejected():
    r = _record()
    r.mark_dispatched()
    with pytest.raises(RuntimeError):
        r.mark_reconciled(ActionStatus.SUCCEEDED, "reobserve")
