"""TEST-ONLY scripted model provider (production fakes are forbidden)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

from orion.application.ports.model import (
    HealthStatus,
    ModelChunk,
    ModelProvider,
    ModelRequest,
)
from orion.domain.models import ModelProfile


class FakeModelProvider(ModelProvider):
    """Scripted, deterministic provider. Used ONLY by tests."""

    def __init__(self, script: dict[str, list[dict[str, Any]]] | None = None) -> None:
        self._script = script or {}
        self.calls: list[ModelRequest] = []
        self.cancelled: list[str] = []

    def name(self) -> str:
        return "fake"

    def health(self) -> HealthStatus:
        return HealthStatus(healthy=True, model_loaded=True, device="fake", num_ctx=8192)

    def inventory(self) -> list[ModelProfile]:
        return [
            ModelProfile(
                id="fake-model",
                digest="fake-digest",
                provider="fake",
                num_ctx=8192,
                warm_tokens_per_sec=1000.0,
                first_token_ms=1.0,
                tool_call_valid_rate=1.0,
                correct_capability_rate=1.0,
            )
        ]

    async def generate(self, req: ModelRequest) -> AsyncIterator[ModelChunk]:
        self.calls.append(req)
        chunks = self._script.get(req.model_id)
        if chunks:
            for c in chunks:
                if c.get("kind") == "raise":
                    raise RuntimeError(c.get("text", "scripted failure"))
                yield ModelChunk(**c)
            return
        yield ModelChunk(kind="delta", text="fake response")
        yield ModelChunk(
            kind="tool_call",
            tool_call={"name": "echo", "parameters": {"text": "ok"}},
            prompt_tokens=10,
            completion_tokens=5,
            finish_reason="stop",
        )

    async def cancel(self, request_id: str) -> None:
        self.cancelled.append(request_id)

    def close(self) -> None:
        pass
