"""Action Gateway tests — RULE-A gating, commit order, Stop, snapshots."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pytest

from orion.application.gateway.action_gateway import ActionGateway
from orion.domain.models import CapabilitySpec, Limits
from orion.shared.enums import ActionStatus, Effect, UndoPolicy
from orion.shared.phase_features import get_current_phase, set_current_phase

pytestmark = pytest.mark.unit


@dataclass
class _FakeResult:
    success: bool = True
    exit_code: int = 0
    stdout: str = "ok"
    stderr: str = ""
    duration_ms: int = 5
    artifact_id: str | None = None
    error: str | None = None


def _inspect_spec() -> CapabilitySpec:
    return CapabilitySpec(
        id="workspace.inspect",
        version="1.0.0",
        description="read only",
        input_schema={},
        output_schema={},
        effects=Effect.READ_ONLY,
        undo=UndoPolicy.NONE,
        limits=Limits(),
        entrypoint="workspace_inspect:main",
    )


def _write_spec() -> CapabilitySpec:
    return CapabilitySpec(
        id="file.write",
        version="1.0.0",
        description="write file",
        input_schema={},
        output_schema={},
        effects=Effect.IDEMPOTENT,
        undo=UndoPolicy.SNAPSHOT,
        limits=Limits(),
        reconcile=True,
        entrypoint="file_tools:write",
    )


@pytest.fixture(autouse=True)
def _phase_zero():
    previous = get_current_phase()
    set_current_phase(0)
    yield
    set_current_phase(previous)


def test_read_only_allowed_in_phase_zero():
    calls: list[str] = []
    gateway = ActionGateway(
        {"workspace.inspect": _inspect_spec()},
        persist_intent=lambda r: calls.append("intended"),
        persist_dispatched=lambda r: calls.append("dispatched"),
        persist_outcome=lambda r: calls.append("outcome"),
        runner=lambda ep, args, limits=None: _FakeResult(),
    )
    result = gateway.dispatch("tsk_1", "workspace.inspect", {"path": "."})
    assert result.success
    assert result.status == ActionStatus.SUCCEEDED
    assert calls == ["intended", "dispatched", "outcome"]


def test_mutating_blocked_in_phase_zero():
    gateway = ActionGateway(
        {"file.write": _write_spec()}, runner=lambda ep, args, limits=None: _FakeResult()
    )
    with pytest.raises(RuntimeError, match="not allowed in phase 0"):
        gateway.dispatch("tsk_1", "file.write", {"path": "a.txt"})


def test_mutating_allowed_from_phase_4_with_snapshot_before_dispatch(tmp_path: Path):
    set_current_phase(4)
    order: list[str] = []
    target = tmp_path / "a.txt"
    target.write_text("before", encoding="utf-8")

    def snapshot_before(path: Path, preimage: str) -> str:
        order.append("snapshot")
        assert preimage  # sha256 precondition captured before dispatch
        return "snap_1"

    def runner(entrypoint: str, args: dict, limits=None) -> _FakeResult:
        order.append("ran")
        return _FakeResult()

    gateway = ActionGateway(
        {"file.write": _write_spec()},
        persist_intent=lambda r: order.append("intended"),
        persist_dispatched=lambda r: order.append("dispatched"),
        persist_outcome=lambda r: order.append("outcome"),
        snapshot_before=snapshot_before,
        runner=runner,
    )
    result = gateway.dispatch("tsk_1", "file.write", {"path": str(target)}, target=str(target))
    assert result.success
    assert order == ["intended", "snapshot", "dispatched", "ran", "outcome"]
    assert result.evidence is not None
    assert result.evidence.hashes.get("post_sha256")


def test_stop_blocks_before_dispatch():
    ran = False

    def runner(entrypoint: str, args: dict, limits=None) -> _FakeResult:
        nonlocal ran
        ran = True
        return _FakeResult()

    gateway = ActionGateway(
        {"workspace.inspect": _inspect_spec()},
        stop_flag=lambda: True,
        runner=runner,
    )
    result = gateway.dispatch("tsk_1", "workspace.inspect", {"path": "."})
    assert not result.success
    assert result.status == ActionStatus.FAILED
    assert not ran


def test_intent_redacts_secrets():
    seen: list[object] = []
    gateway = ActionGateway(
        {"workspace.inspect": _inspect_spec()},
        persist_intent=lambda r: seen.append(r.intent.args_redacted if r.intent else None),
        runner=lambda ep, args, limits=None: _FakeResult(),
    )
    gateway.dispatch("tsk_1", "workspace.inspect", {"path": ".", "api_token": "sekrit"})
    assert seen == [{"path": ".", "api_token": "<redacted>"}]


def test_invalid_args_rejected_before_intent():
    from dataclasses import replace

    persisted: list[object] = []
    spec = replace(
        _inspect_spec(),
        input_schema={
            "type": "object",
            "properties": {"path": {"type": "string"}},
            "required": ["path"],
            "additionalProperties": False,
        },
    )
    gateway = ActionGateway(
        {"workspace.inspect": spec},
        persist_intent=lambda r: persisted.append(r),
        runner=lambda ep, args, limits=None: _FakeResult(),
    )
    with pytest.raises(ValueError, match="missing required property 'path'"):
        gateway.dispatch("tsk_1", "workspace.inspect", {})
    with pytest.raises(ValueError, match="unexpected property"):
        gateway.dispatch("tsk_1", "workspace.inspect", {"path": ".", "bogus": 1})
    assert persisted == []
