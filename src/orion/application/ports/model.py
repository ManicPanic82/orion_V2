"""Application ports — provider-neutral interfaces.

Domain/application layers depend only on these Protocol contracts.
Concrete adapters live in infrastructure/ and must NOT import from application/.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any, Protocol, runtime_checkable

from orion.domain.models import ModelProfile
from orion.shared.enums import SourceLabel

# ──────────────────────────────────────────────────────────────────────
# Model provider
# ──────────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class LabelledMessage:
    role: str  # user | assistant | tool | system
    content: str
    source: SourceLabel
    tokens: int | None = None


@dataclass(frozen=True)
class ModelChunk:
    kind: str  # delta | thinking | tool_call | usage | done | error
    text: str = ""
    tool_call: dict[str, Any] | None = None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    finish_reason: str | None = None


@dataclass(frozen=True)
class ModelRequest:
    request_id: str
    model_id: str
    messages: tuple[LabelledMessage, ...]
    tools: tuple[dict[str, Any], ...]
    num_ctx: int
    num_predict: int
    temperature: float
    thinking: bool
    stop: tuple[str, ...]
    response_format: dict[str, Any] | None = None
    keep_alive: str = "5m"
    deadline_ms: int = 30_000


@dataclass(frozen=True)
class HealthStatus:
    healthy: bool
    model_loaded: bool = False
    device: str = ""
    num_ctx: int = 0
    error: str | None = None


@runtime_checkable
class ModelProvider(Protocol):
    """Provider-neutral model interface — only ollama_adapter.py imports Ollama."""

    def name(self) -> str: ...
    def health(self) -> HealthStatus: ...
    def inventory(self) -> list[ModelProfile]: ...
    # NOTE: plain ``def`` returning an async iterator — implementations are
    # ``async def`` generators. Declaring this ``async def`` would make the
    # return type a coroutine, which is wrong for streaming generators.
    def generate(self, req: ModelRequest) -> AsyncIterator[ModelChunk]: ...
    async def cancel(self, request_id: str) -> None: ...
    def close(self) -> None: ...
