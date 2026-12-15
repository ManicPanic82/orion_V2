"""Ollama adapter — the ONLY module that imports the Ollama HTTP API.

Provider-neutral interface via application.ports.ModelProvider.
Binds Ollama to loopback, disables cloud (OLLAMA_NO_CLOUD=1), pins the
inference device by GPU UUID, and sets num_ctx explicitly.

Health and inventory are synchronous probes (short timeouts, loopback);
generation is an async NDJSON stream with per-chunk read timeouts and a
total deadline. Cancellation closes the in-flight response (the runtime
also cancels the consuming task).
"""

from __future__ import annotations

import asyncio
import json
import os
import time
from collections.abc import AsyncIterator
from typing import Any

import httpx

from orion.application.ports.model import (
    HealthStatus,
    ModelChunk,
    ModelProvider,
    ModelRequest,
)
from orion.domain.models import ModelProfile

PROBE_TIMEOUT_S = 3.0
DEFAULT_READ_TIMEOUT_S = 60.0


class OllamaAdapter(ModelProvider):
    """Adapter to Ollama's chat endpoint."""

    def __init__(
        self,
        host: str = "127.0.0.1",
        port: int = 11434,
        model_id: str = "orion-heretic-q4km",
        gpu_uuid: str | None = None,
        num_ctx: int = 8192,
        transport: httpx.AsyncBaseTransport | None = None,
        read_timeout_s: float = DEFAULT_READ_TIMEOUT_S,
    ) -> None:
        self.host = host
        self.port = port
        self.model_id = model_id
        self.gpu_uuid = gpu_uuid
        self.num_ctx = num_ctx
        self._transport = transport  # tests inject httpx.MockTransport
        self._read_timeout_s = read_timeout_s
        self._inflight: dict[str, httpx.Response] = {}

    @property
    def base_url(self) -> str:
        return f"http://{self.host}:{self.port}"

    def name(self) -> str:
        return "ollama"

    # ── probe ─────────────────────────────────────────────────────────
    def health(self) -> HealthStatus:
        try:
            response = httpx.get(f"{self.base_url}/api/version", timeout=PROBE_TIMEOUT_S)
            response.raise_for_status()
        except httpx.HTTPError as exc:
            return HealthStatus(healthy=False, error=f"unreachable: {exc}")
        loaded = self._loaded_model()
        if loaded is None:
            return HealthStatus(
                healthy=True, model_loaded=False, device="not_loaded", num_ctx=self.num_ctx
            )
        size = int(loaded.get("size") or 0)
        vram = int(loaded.get("size_vram") or 0)
        if size and vram >= size:
            device = "gpu"
        elif vram:
            device = "partial"
        else:
            device = "cpu"
        return HealthStatus(
            healthy=True,
            model_loaded=True,
            device=device,
            num_ctx=self.num_ctx,
            error=None if device == "gpu" else f"model running on {device}",
        )

    def _loaded_model(self) -> dict[str, Any] | None:
        try:
            response = httpx.get(f"{self.base_url}/api/ps", timeout=PROBE_TIMEOUT_S)
            response.raise_for_status()
            models = response.json().get("models", [])
        except (httpx.HTTPError, ValueError):
            return None
        for model in models:
            name = str(model.get("name") or model.get("model") or "")
            if name == self.model_id or name.startswith(self.model_id):
                found: dict[str, Any] = model
                return found
        return None

    def loaded_models(self) -> list[str]:
        """Model names currently resident in the Ollama server (/api/ps)."""
        try:
            response = httpx.get(f"{self.base_url}/api/ps", timeout=PROBE_TIMEOUT_S)
            response.raise_for_status()
            models = response.json().get("models", [])
        except (httpx.HTTPError, ValueError):
            return []
        return [str(m.get("name") or m.get("model") or "") for m in models if m]

    def unload(self, model_id: str) -> None:
        """Ask Ollama to unload a model (keep_alive=0)."""
        try:
            httpx.post(
                f"{self.base_url}/api/generate",
                json={"model": model_id, "keep_alive": 0},
                timeout=PROBE_TIMEOUT_S,
            )
        except httpx.HTTPError:
            return

    def inventory(self) -> list[ModelProfile]:
        try:
            response = httpx.get(f"{self.base_url}/api/tags", timeout=PROBE_TIMEOUT_S)
            response.raise_for_status()
            models = response.json().get("models", [])
        except (httpx.HTTPError, ValueError):
            return []
        return [
            ModelProfile(
                id=str(m.get("name", "")),
                digest=str(m.get("digest", "")),
                provider="ollama",
                num_ctx=self.num_ctx,
            )
            for m in models
        ]

    # ── generation ────────────────────────────────────────────────────
    def _payload(self, req: ModelRequest) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": req.model_id or self.model_id,
            "messages": [{"role": m.role, "content": m.content} for m in req.messages],
            "stream": True,
            "think": req.thinking,
            "keep_alive": req.keep_alive,
            "options": {
                "num_ctx": req.num_ctx,
                "num_predict": req.num_predict,
                "temperature": req.temperature,
            },
        }
        if req.tools:
            payload["tools"] = list(req.tools)
        if req.stop:
            payload["options"]["stop"] = list(req.stop)
        if req.response_format is not None:
            payload["format"] = req.response_format
        return payload

    async def generate(self, req: ModelRequest) -> AsyncIterator[ModelChunk]:
        deadline = time.monotonic() + req.deadline_ms / 1000.0
        timeout = httpx.Timeout(connect=5.0, read=self._read_timeout_s, write=10.0, pool=5.0)
        try:
            async with (
                httpx.AsyncClient(
                    base_url=self.base_url, timeout=timeout, transport=self._transport
                ) as client,
                client.stream("POST", "/api/chat", json=self._payload(req)) as response,
            ):
                self._inflight[req.request_id] = response
                if response.status_code != 200:
                    body = (await response.aread()).decode("utf-8", errors="replace")
                    yield ModelChunk(
                        kind="error", text=f"HTTP {response.status_code}: {body[:500]}"
                    )
                    return
                async for line in response.aiter_lines():
                    if time.monotonic() >= deadline:
                        yield ModelChunk(kind="error", text=f"timeout after {req.deadline_ms}ms")
                        return
                    if not line.strip():
                        continue
                    try:
                        item = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    message = item.get("message", {})
                    if message.get("thinking"):
                        yield ModelChunk(kind="thinking", text=str(message["thinking"]))
                    if message.get("content"):
                        yield ModelChunk(kind="delta", text=str(message["content"]))
                    for call in message.get("tool_calls") or []:
                        yield ModelChunk(kind="tool_call", tool_call=dict(call.get("function", {})))
                    if item.get("done"):
                        yield ModelChunk(
                            kind="usage",
                            prompt_tokens=item.get("prompt_eval_count"),
                            completion_tokens=item.get("eval_count"),
                        )
                        yield ModelChunk(
                            kind="done", finish_reason=str(item.get("done_reason") or "stop")
                        )
                        return
        except asyncio.CancelledError:
            raise
        except httpx.HTTPError as exc:
            yield ModelChunk(kind="error", text=f"{type(exc).__name__}: {exc}")
        finally:
            self._inflight.pop(req.request_id, None)

    async def cancel(self, request_id: str) -> None:
        response = self._inflight.get(request_id)
        if response is not None:
            await response.aclose()

    def close(self) -> None:
        self._inflight.clear()

    def server_env(self) -> dict[str, str]:
        """Environment for the Ollama server process (loopback + no-cloud + pin)."""
        env = os.environ.copy()
        env["OLLAMA_NO_CLOUD"] = "1"
        env["OLLAMA_HOST"] = f"{self.host}:{self.port}"
        if self.gpu_uuid is not None:
            env["CUDA_VISIBLE_DEVICES"] = self.gpu_uuid
        return env
