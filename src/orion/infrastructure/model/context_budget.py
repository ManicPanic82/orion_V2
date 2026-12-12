"""Context budgeting + template contracts (ROADMAP §6.5)."""

from __future__ import annotations

from dataclasses import dataclass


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


def estimate_tokens(text: str) -> int:
    """Rough estimate (~4 chars/token) — host compares with reported prompt_tokens."""
    return max(1, len(text) // 4)
