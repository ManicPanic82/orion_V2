"""Request builder — turns a conversation into a budgeted ModelRequest.

Enforces the ContextBudget before every call (ROADMAP §6.5):

- system prompt and tool schemas are truncated to their pools;
- history is included newest-first while it fits the memory pool
  (tool-output turns draw from the tool-output pool);
- the current user message is required; if it alone exceeds the remaining
  input space it is truncated with an explicit marker;
- num_predict is the reply pool, and the whole request is asserted to fit
  the context window.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from orion.application.cognitive.context_budget import ContextBudget, estimate_tokens
from orion.application.ports.model import LabelledMessage, ModelRequest
from orion.shared.enums import SourceLabel

TRUNCATION_MARKER = "\n…[truncated to fit context budget]"


@dataclass(frozen=True)
class HistoryTurn:
    role: str  # user | assistant | tool | system
    content: str
    source: SourceLabel = SourceLabel.USER


def _clip(text: str, max_tokens: int) -> str:
    max_chars = max_tokens * 4
    if len(text) <= max_chars:
        return text
    return text[: max(0, max_chars - len(TRUNCATION_MARKER))] + TRUNCATION_MARKER


def _fit_tools(
    tools: Sequence[dict[str, object]], max_tokens: int
) -> tuple[dict[str, object], ...]:
    kept: list[dict[str, object]] = []
    used = 0
    for tool in tools:
        cost = estimate_tokens(json.dumps(tool))
        if used + cost > max_tokens and kept:
            break
        kept.append(tool)
        used += cost
    return tuple(kept)


def build_request(
    *,
    request_id: str,
    model_id: str,
    system_prompt: str,
    history: Sequence[HistoryTurn],
    user_message: str,
    budget: ContextBudget,
    num_ctx: int,
    tools: Sequence[dict[str, object]] = (),
    temperature: float = 0.0,
    thinking: bool = False,
    stop: Sequence[str] = (),
    deadline_ms: int = 30_000,
    keep_alive: str = "5m",
    response_format: dict[str, Any] | None = None,
) -> ModelRequest:
    messages: list[LabelledMessage] = []
    if system_prompt:
        messages.append(
            LabelledMessage(
                role="system",
                content=_clip(system_prompt, budget.system_tokens),
                source=SourceLabel.HOST,
            )
        )

    # Reserve space for the required user message first.
    system_used = estimate_tokens(messages[0].content) if messages else 0
    tools_fitted = _fit_tools(tools, budget.tool_schema_tokens)
    tools_used = estimate_tokens(json.dumps(list(tools_fitted))) if tools_fitted else 0
    reserved = system_used + tools_used + budget.reply_tokens + budget.plan_state_tokens
    available = num_ctx - reserved
    if available <= 0:
        raise ValueError(f"Context window {num_ctx} cannot hold system prompt, tools and reply")

    user_content = user_message
    user_tokens = estimate_tokens(user_content)
    if user_tokens >= available:
        user_content = _clip(user_content, max(1, available - 1))
        user_tokens = estimate_tokens(user_content)

    memory_left = budget.memory_tokens
    tool_output_left = budget.tool_output_tokens
    history_tokens = available - user_tokens
    included: list[LabelledMessage] = []
    for turn in reversed(history):
        cost = estimate_tokens(turn.content)
        if turn.role == "tool":
            if cost > tool_output_left:
                break
            tool_output_left -= cost
        else:
            if cost > memory_left:
                break
            memory_left -= cost
        if cost > history_tokens:
            break
        history_tokens -= cost
        included.append(LabelledMessage(role=turn.role, content=turn.content, source=turn.source))
    messages.extend(reversed(included))
    messages.append(LabelledMessage(role="user", content=user_content, source=SourceLabel.USER))

    estimated = sum(estimate_tokens(m.content) for m in messages)
    if estimated + budget.reply_tokens > num_ctx:
        raise ValueError(f"Budget violation: {estimated} + reply > {num_ctx}")

    return ModelRequest(
        request_id=request_id,
        model_id=model_id,
        messages=tuple(messages),
        tools=tools_fitted,
        num_ctx=num_ctx,
        num_predict=budget.reply_tokens,
        temperature=temperature,
        thinking=thinking,
        stop=tuple(stop),
        deadline_ms=deadline_ms,
        keep_alive=keep_alive,
        response_format=response_format,
    )
