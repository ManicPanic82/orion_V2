"""Ollama adapter: stream mapping, errors, cancel registration, probes."""

from __future__ import annotations

import asyncio
import json
from typing import Any

import httpx
import pytest

from orion.application.ports.model import ModelRequest
from orion.infrastructure.model.ollama_adapter import OllamaAdapter

pytestmark = pytest.mark.unit


def _request(**overrides: Any) -> ModelRequest:
    kwargs: dict[str, Any] = {
        "request_id": "req_1",
        "model_id": "orion-heretic-q4km",
        "messages": (),
        "tools": (),
        "num_ctx": 8192,
        "num_predict": 128,
        "temperature": 0.0,
        "thinking": False,
        "stop": (),
    }
    kwargs.update(overrides)
    return ModelRequest(**kwargs)


def _collect(adapter: OllamaAdapter, req: ModelRequest) -> list[Any]:
    async def run() -> list[Any]:
        return [chunk async for chunk in adapter.generate(req)]

    return asyncio.run(run())


def test_generate_maps_stream_chunks() -> None:
    lines = [
        {"message": {"content": "Hel"}, "done": False},
        {"message": {"thinking": "hmm"}, "done": False},
        {"message": {"content": "lo"}, "done": False},
        {
            "message": {
                "content": "",
                "tool_calls": [{"function": {"name": "echo", "arguments": {}}}],
            },
            "done": False,
        },
        {
            "message": {"content": ""},
            "done": True,
            "done_reason": "stop",
            "prompt_eval_count": 11,
            "eval_count": 3,
        },
    ]
    body = "\n".join(json.dumps(line) for line in lines)

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/chat"
        payload = json.loads(request.content)
        assert payload["stream"] is True
        assert payload["options"]["num_ctx"] == 8192
        return httpx.Response(200, content=body)

    adapter = OllamaAdapter(transport=httpx.MockTransport(handler))
    chunks = _collect(adapter, _request())

    assert [c.kind for c in chunks] == ["delta", "thinking", "delta", "tool_call", "usage", "done"]
    assert [c.text for c in chunks if c.kind == "delta"] == ["Hel", "lo"]
    assert chunks[3].tool_call == {"name": "echo", "arguments": {}}
    assert chunks[4].prompt_tokens == 11
    assert chunks[4].completion_tokens == 3
    assert chunks[5].finish_reason == "stop"
    assert adapter._inflight == {}  # request unregistered


def test_generate_reports_http_error() -> None:
    adapter = OllamaAdapter(
        transport=httpx.MockTransport(lambda request: httpx.Response(500, content=b"boom"))
    )
    chunks = _collect(adapter, _request())
    assert chunks[-1].kind == "error"
    assert "HTTP 500" in chunks[-1].text


def test_generate_reports_connection_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    adapter = OllamaAdapter(transport=httpx.MockTransport(handler))
    chunks = _collect(adapter, _request())
    assert chunks[-1].kind == "error"
    assert "ConnectError" in chunks[-1].text


def test_generate_enforces_deadline() -> None:
    body = json.dumps({"message": {"content": "x"}, "done": False})
    adapter = OllamaAdapter(
        transport=httpx.MockTransport(lambda request: httpx.Response(200, content=body))
    )
    chunks = _collect(adapter, _request(deadline_ms=0))
    assert chunks[-1].kind == "error"
    assert "timeout" in chunks[-1].text


def test_cancel_unknown_request_is_a_noop() -> None:
    adapter = OllamaAdapter()
    asyncio.run(adapter.cancel("never-seen"))
    adapter.close()


class _FakeResponse:
    def __init__(self, payload: Any = None, status_error: bool = False) -> None:
        self._payload = payload
        self._status_error = status_error

    def raise_for_status(self) -> None:
        if self._status_error:
            raise httpx.HTTPStatusError("bad", request=None, response=None)  # type: ignore[arg-type]

    def json(self) -> Any:
        return self._payload


def _patch_probes(monkeypatch: pytest.MonkeyPatch, mapping: dict[str, Any]) -> None:
    def fake_get(url: str, timeout: float) -> _FakeResponse:
        for suffix, response in mapping.items():
            if url.endswith(suffix):
                return response
        return _FakeResponse(status_error=True)

    monkeypatch.setattr("orion.infrastructure.model.ollama_adapter.httpx.get", fake_get)


def test_health_unreachable(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_probes(monkeypatch, {"/api/version": _FakeResponse(status_error=True)})
    health = OllamaAdapter().health()
    assert health.healthy is False
    assert health.error is not None


def test_health_model_not_loaded(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_probes(
        monkeypatch,
        {"/api/version": _FakeResponse({}), "/api/ps": _FakeResponse({"models": []})},
    )
    health = OllamaAdapter().health()
    assert health.healthy is True
    assert health.model_loaded is False


def test_health_gpu_vs_cpu(monkeypatch: pytest.MonkeyPatch) -> None:
    loaded_gpu = {"models": [{"name": "orion-heretic-q4km:latest", "size": 100, "size_vram": 100}]}
    _patch_probes(
        monkeypatch,
        {"/api/version": _FakeResponse({}), "/api/ps": _FakeResponse(loaded_gpu)},
    )
    health = OllamaAdapter().health()
    assert health.device == "gpu"
    assert health.error is None

    loaded_cpu = {"models": [{"name": "orion-heretic-q4km:latest", "size": 100, "size_vram": 0}]}
    _patch_probes(
        monkeypatch,
        {"/api/version": _FakeResponse({}), "/api/ps": _FakeResponse(loaded_cpu)},
    )
    health = OllamaAdapter().health()
    assert health.device == "cpu"
    assert health.error is not None


def test_inventory_lists_models(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_probes(
        monkeypatch,
        {"/api/tags": _FakeResponse({"models": [{"name": "m1", "digest": "d1"}]})},
    )
    inventory = OllamaAdapter().inventory()
    assert [(p.id, p.digest) for p in inventory] == [("m1", "d1")]


def test_server_env_pins_device_and_disables_cloud() -> None:
    adapter = OllamaAdapter(gpu_uuid="GPU-test", port=9999)
    env = adapter.server_env()
    assert env["OLLAMA_NO_CLOUD"] == "1"
    assert env["OLLAMA_HOST"] == "127.0.0.1:9999"
    assert env["CUDA_VISIBLE_DEVICES"] == "GPU-test"
