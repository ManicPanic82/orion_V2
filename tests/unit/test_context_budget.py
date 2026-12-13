"""Context budget: allocation always sums to the context window."""

from __future__ import annotations

import pytest

from orion.application.cognitive.context_budget import ContextBudget, estimate_tokens

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("num_ctx", [2048, 4096, 8192, 16384, 32768])
def test_for_context_sums_exactly_to_window(num_ctx: int):
    budget = ContextBudget.for_context(num_ctx)
    assert budget.total == num_ctx
    assert budget.reply_tokens >= 512
    assert all(
        pool > 0
        for pool in (
            budget.system_tokens,
            budget.tool_schema_tokens,
            budget.plan_state_tokens,
            budget.memory_tokens,
            budget.tool_output_tokens,
        )
    )


def test_for_context_rejects_tiny_windows():
    with pytest.raises(ValueError, match="too small"):
        ContextBudget.for_context(1024)


def test_estimate_tokens_is_chars_over_four():
    assert estimate_tokens("") == 1
    assert estimate_tokens("x" * 400) == 100
