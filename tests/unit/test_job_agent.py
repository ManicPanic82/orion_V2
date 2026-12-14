"""Coding-job agent loop: tool dispatch via gateway, bounded steps, one repair."""

from __future__ import annotations

import asyncio
import json

import pytest

from orion.application.cognitive.job_agent import CodingJobAgent
from orion.application.cognitive.job_definitions import J1_EXPLAIN
from orion.application.gateway.action_gateway import DispatchResult
from orion.application.ports.model import ModelChunk
from orion.capabilities.workspace_inspect import WorkspaceInspect
from orion.shared.enums import ActionStatus

pytestmark = pytest.mark.unit


class ScriptedModel:
    """One scripted turn per call (last turn repeats)."""

    def __init__(self, turns: list[list[dict]]) -> None:
        self.turns = turns
        self.calls = []

    def name(self) -> str:
        return "scripted"

    def health(self):  # noqa: ANN201 - test double
        return None

    def inventory(self):  # noqa: ANN201 - test double
        return []

    async def generate(self, request):  # noqa: ANN001, ANN201
        self.calls.append(request)
        turn = self.turns[min(len(self.calls) - 1, len(self.turns) - 1)]
        for item in turn:
            yield ModelChunk(**item)

    async def cancel(self, request_id: str) -> None:
        return None

    def close(self) -> None:
        return None


class FakeGateway:
    def __init__(self, success: bool = True) -> None:
        self.calls: list[tuple[str, dict]] = []
        self.success = success

    def dispatch(self, task_id, capability_id, args, target=None):  # noqa: ANN001, ANN201
        self.calls.append((capability_id, args))
        return DispatchResult(
            success=self.success,
            record_id=f"act_{len(self.calls)}",
            status=ActionStatus.SUCCEEDED if self.success else ActionStatus.FAILED,
            effect="read_only",
            output={"output": {"files": ["a.txt"], "counts": {"total": 1}}},
        )


def _agent(model: ScriptedModel, gateway: FakeGateway) -> CodingJobAgent:
    return CodingJobAgent(
        model,  # type: ignore[arg-type]
        gateway,  # type: ignore[arg-type]
        {"workspace.inspect": WorkspaceInspect().spec},
    )


def _final(answer: dict) -> list[dict]:
    return [{"kind": "delta", "text": json.dumps(answer)}]


VALID_J1 = {
    "citations": [{"path": "src/orion/ui/app.py", "symbol": "class MainWindow"}],
    "answer": "Settings are rendered by MainWindow.",
}


def test_tool_call_then_final_answer() -> None:
    model = ScriptedModel(
        [
            [
                {
                    "kind": "tool_call",
                    "tool_call": {"name": "workspace.inspect", "arguments": {"path": "."}},
                }
            ],
            _final(VALID_J1),
        ]
    )
    gateway = FakeGateway()
    run = asyncio.run(_agent(model, gateway).run(J1_EXPLAIN, ".", "Where is settings handled?"))
    assert run.error is None
    assert run.final == VALID_J1
    assert run.steps == 2
    assert gateway.calls == [("workspace.inspect", {"path": "."})]
    assert run.tool_actions == ["act_1"]
    # The host result was fed back as a tool message before the final answer.
    roles = [m.role for m in model.calls[1].messages]
    assert "tool" in roles


def test_invalid_output_is_repaired_once() -> None:
    model = ScriptedModel([[{"kind": "delta", "text": "not json"}], _final(VALID_J1)])
    run = asyncio.run(_agent(model, FakeGateway()).run(J1_EXPLAIN, ".", "Explain"))
    assert run.final == VALID_J1
    assert run.repaired is True
    assert run.error is None


def test_two_invalid_outputs_fail() -> None:
    model = ScriptedModel(
        [[{"kind": "delta", "text": "nope"}], [{"kind": "delta", "text": "still nope"}]]
    )
    run = asyncio.run(_agent(model, FakeGateway()).run(J1_EXPLAIN, ".", "Explain"))
    assert run.final is None
    assert "one repair" in (run.error or "")


def test_unavailable_tool_is_not_dispatched() -> None:
    model = ScriptedModel(
        [
            [
                {
                    "kind": "tool_call",
                    "tool_call": {"name": "file.write", "arguments": {"path": "x", "content": "y"}},
                }
            ],
            _final(VALID_J1),
        ]
    )
    gateway = FakeGateway()
    run = asyncio.run(_agent(model, gateway).run(J1_EXPLAIN, ".", "Explain"))
    assert gateway.calls == []
    assert run.final == VALID_J1
    assert any(m.role == "tool" and "not available" in m.content for m in model.calls[1].messages)


def test_max_steps_is_bounded() -> None:
    model = ScriptedModel(
        [
            [
                {
                    "kind": "tool_call",
                    "tool_call": {"name": "workspace.inspect", "arguments": {"path": "."}},
                }
            ]
        ]
    )
    run = asyncio.run(_agent(model, FakeGateway()).run(J1_EXPLAIN, ".", "Explain"))
    assert run.final is None
    assert "max_steps" in (run.error or "")
    assert run.steps == J1_EXPLAIN.max_steps


def test_model_error_chunk_stops_the_run() -> None:
    model = ScriptedModel([[{"kind": "error", "text": "provider exploded"}]])
    run = asyncio.run(_agent(model, FakeGateway()).run(J1_EXPLAIN, ".", "Explain"))
    assert run.final is None
    assert "provider exploded" in (run.error or "")
