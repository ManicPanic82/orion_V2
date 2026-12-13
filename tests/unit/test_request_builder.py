"""Request builder: budget enforced before every model call."""

from __future__ import annotations

import pytest

from orion.application.cognitive.context_budget import ContextBudget
from orion.application.cognitive.request_builder import HistoryTurn, build_request

pytestmark = pytest.mark.unit

BUDGET = ContextBudget.for_context(8192)


def _build(**overrides):
    kwargs = {
        "request_id": "req_1",
        "model_id": "orion-heretic-q4km",
        "system_prompt": "You are Orion.",
        "history": [],
        "user_message": "hello",
        "budget": BUDGET,
        "num_ctx": 8192,
    }
    kwargs.update(overrides)
    return build_request(**kwargs)


def test_simple_request_shape():
    req = _build()
    assert req.num_ctx == 8192
    assert req.num_predict == BUDGET.reply_tokens
    assert [m.role for m in req.messages] == ["system", "user"]
    assert req.messages[-1].content == "hello"


def test_system_prompt_is_clipped_to_budget():
    req = _build(system_prompt="s" * (BUDGET.system_tokens * 4 * 3))
    assert len(req.messages[0].content) <= BUDGET.system_tokens * 4
    assert "truncated" in req.messages[0].content


def test_history_is_trimmed_newest_first():
    # Each turn is 60% of the memory pool: the newest fits, the older cannot.
    size = BUDGET.memory_tokens * 4 * 6 // 10
    old_turn = HistoryTurn(role="user", content="y" * size)
    new_turn = HistoryTurn(role="user", content="x" * size)
    req = _build(history=[old_turn, new_turn])
    assert len([m for m in req.messages if m.role == "user"]) == 2  # newest + current
    assert any(m.content.startswith("x") for m in req.messages)
    assert not any(m.content.startswith("y") for m in req.messages)


def test_tool_outputs_use_their_own_pool():
    tool_turn = HistoryTurn(role="tool", content="t" * (BUDGET.tool_output_tokens * 4 + 100))
    req = _build(history=[tool_turn])
    assert not any(m.role == "tool" for m in req.messages)  # too big to fit its pool


def test_tools_are_fitted_to_schema_budget():
    big_tool = {
        "type": "function",
        "function": {"name": "big", "description": "d" * (BUDGET.tool_schema_tokens * 4)},
    }
    small_tool = {"type": "function", "function": {"name": "small", "parameters": {}}}
    req = _build(tools=[big_tool, small_tool])
    assert [t["function"]["name"] for t in req.tools] == ["big"]  # first fits, second cut


def test_huge_user_message_is_truncated_with_marker():
    req = _build(user_message="u" * 8192 * 4 * 2)
    user = req.messages[-1]
    assert len(user.content) < 8192 * 4
    assert "truncated" in user.content


def test_impossible_context_raises():
    with pytest.raises(ValueError, match="cannot hold"):
        _build(num_ctx=2048, budget=ContextBudget.for_context(32768))
