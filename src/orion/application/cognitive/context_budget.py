"""Context budgeting + template contracts (ROADMAP §6.5).

The budget is policy, so it lives in the application layer. Every model
request is built from a budget derived from the configured context window:
the allocation always sums to exactly ``num_ctx`` (input pools + reply).
"""

from __future__ import annotations

from dataclasses import dataclass

REPLY_MIN = 512
REPLY_MAX = 2048

# Share of the non-reply space per input pool.
_SYSTEM = 0.20
_TOOL_SCHEMA = 0.20
_PLAN_STATE = 0.10
_MEMORY = 0.30
_TOOL_OUTPUT = 0.20


@dataclass(frozen=True)
class ContextBudget:
    """Fixed allocation enforced before every model request."""

    system_tokens: int = 2000
    tool_schema_tokens: int = 2000
    plan_state_tokens: int = 1000
    memory_tokens: int = 2000
    tool_output_tokens: int = 2000
    reply_tokens: int = 1000

    @property
    def total(self) -> int:
        return (
            self.system_tokens
            + self.tool_schema_tokens
            + self.plan_state_tokens
            + self.memory_tokens
            + self.tool_output_tokens
            + self.reply_tokens
        )

    @property
    def input_tokens(self) -> int:
        return self.total - self.reply_tokens

    @classmethod
    def for_context(cls, num_ctx: int) -> ContextBudget:
        """Scale the allocation to a context window (sums to exactly num_ctx)."""
        if num_ctx < 2048:
            raise ValueError(f"Context window too small for Orion: {num_ctx}")
        reply = min(REPLY_MAX, max(REPLY_MIN, num_ctx // 8))
        pool = num_ctx - reply
        system = int(pool * _SYSTEM)
        tools = int(pool * _TOOL_SCHEMA)
        plan = int(pool * _PLAN_STATE)
        memory = int(pool * _MEMORY)
        tool_output = pool - system - tools - plan - memory  # remainder, exact
        return cls(
            system_tokens=system,
            tool_schema_tokens=tools,
            plan_state_tokens=plan,
            memory_tokens=memory,
            tool_output_tokens=tool_output,
            reply_tokens=reply,
        )


def estimate_tokens(text: str) -> int:
    """Rough estimate (~4 chars/token) — host compares with reported prompt_tokens."""
    return max(1, len(text) // 4)
