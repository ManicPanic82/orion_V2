"""Ollama adapter — the ONLY module that imports the Ollama client.

Provider-neutral interface via application.ports.ModelProvider.
Binds Ollama to loopback, disables cloud (OLLAMA_NO_CLOUD=1),
pins the inference device by GPU UUID, sets num_ctx explicitly.
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from typing import Any

from orion.application.ports.model import (
    HealthStatus,
    ModelChunk,
    ModelProvider,
    ModelRequest,
)
from orion.domain.models import ModelProfile


class OllamaAdapter(ModelProvider):
    """Adapter to Ollama's chat endpoint.

    Uses the `ollama` Python library (async). Binds to 127.0.0.1:11434,
    sets OLLAMA_NO_CLOUD=1, and pins CUDA_VISIBLE_DEVICES by UUID.
    """

    def __init__(
        self,
        host: str = "127.0.0.1",
        port: int = 11434,
        model_id: str = "orion-heretic-q4km",
        gpu_uuid: str | None = None,
        num_ctx: int = 8192,
    ):
        self.host = host
        self.port = port
        self.model_id = model_id
        self.gpu_uuid = gpu_uuid
        self.num_ctx = num_ctx
        self._client: Any | None = None

    def name(self) -> str:
        return "ollama"

    def health(self) -> HealthStatus:
        if self._client is None:
            return HealthStatus(healthy=False, error="not connected")
        return HealthStatus(
            healthy=True,
            model_loaded=True,
            device=f"cuda:{self.gpu_uuid or 'auto'}",
            num_ctx=self.num_ctx,
        )

    def inventory(self) -> list[ModelProfile]:
        return [
            ModelProfile(
                id=self.model_id,
                digest="",
                provider="ollama",
                num_ctx=self.num_ctx,
            )
        ]

    async def generate(self, req: ModelRequest) -> AsyncIterator[ModelChunk]:
        """Stream chat completions. Raises NotImplementedError — Phase 2."""
        if req.request_id:  # always true; keeps the async-generator shape
            raise NotImplementedError("OllamaAdapter.generate implemented in Phase 2")
        yield ModelChunk(kind="error")  # pragma: no cover - unreachable

    async def cancel(self, request_id: str) -> None:
        raise NotImplementedError("OllamaAdapter.cancel implemented in Phase 2")

    def close(self) -> None:
        self._client = None

    def server_env(self) -> dict[str, str]:
        """Environment for the Ollama server process (loopback + no-cloud + pin)."""
        env = os.environ.copy()
        env["OLLAMA_NO_CLOUD"] = "1"
        env["OLLAMA_HOST"] = f"{self.host}:{self.port}"
        if self.gpu_uuid is not None:
            env["CUDA_VISIBLE_DEVICES"] = self.gpu_uuid
        return env


# ──────────────────────────────────────────────────────────────────────
# Fake provider — TEST ONLY (orion.infrastructure.model.fake_provider)
# ──────────────────────────────────────────────────────────────────────


class FakeModelProvider(ModelProvider):
    """Scripted, deterministic provider. Used ONLY by tests (tests/fakes)."""

    def __init__(self, script: dict[str, list[dict[str, Any]]] | None = None) -> None:
        self._script = script or {}
        self.calls: list[ModelRequest] = []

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
        pass

    def close(self) -> None:
        pass
