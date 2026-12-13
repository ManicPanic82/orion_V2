"""Named-pipe resident service over the DACL pipe (Spike C)."""

from __future__ import annotations

import threading
import uuid
from pathlib import Path

import pytest

from orion.infrastructure.ipc.session import open_session
from orion.resident.service import ResidentService

pytestmark = pytest.mark.integration

KEY = b"k" * 16


def _unique_pipe() -> str:
    return f"orion-test-{uuid.uuid4().hex[:8]}"


def _status() -> dict[str, object]:
    return {
        "op": "status",
        "ok": True,
        "sqlite_version": "3.55.0",
        "schema_version": 4,
        "stopped": False,
        "pid": 4242,
    }


def _start(tmp_path: Path, name: str, key: bytes = KEY) -> threading.Thread:
    service = ResidentService(
        status_provider=_status,
        stop_state_path=tmp_path / "stop.json",
        pipe_name=name,
        install_key=key,
    )
    thread = threading.Thread(target=service.serve_once, daemon=True)
    thread.start()
    return thread


def test_status_roundtrip(tmp_path: Path) -> None:
    name = _unique_pipe()
    thread = _start(tmp_path, name)
    with open_session(name, timeout_s=5.0, install_key=KEY) as client:
        client.send({"op": "status"})
        response = client.recv()
    thread.join(timeout=5)
    assert response["op"] == "status"
    assert response["sqlite_version"] == "3.55.0"
    assert response["schema_version"] == 4


def test_stop_persists_stopped_state(tmp_path: Path) -> None:
    name = _unique_pipe()
    thread = _start(tmp_path, name)
    with open_session(name, timeout_s=5.0, install_key=KEY) as client:
        client.send({"op": "stop"})
        response = client.recv()
    thread.join(timeout=5)
    assert response["ok"] is True
    assert response["state"]["stopped"] is True
    assert (tmp_path / "stop.json").exists()


def test_wrong_install_key_is_rejected(tmp_path: Path) -> None:
    name = _unique_pipe()
    thread = _start(tmp_path, name)
    with pytest.raises(RuntimeError, match="peer_unverified"):
        open_session(name, timeout_s=5.0, install_key=b"x" * 16)
    thread.join(timeout=5)


def test_unknown_op_returns_error(tmp_path: Path) -> None:
    name = _unique_pipe()
    thread = _start(tmp_path, name)
    with open_session(name, timeout_s=5.0, install_key=KEY) as client:
        client.send({"op": "explode"})
        response = client.recv()
    thread.join(timeout=5)
    assert response == {"op": "error", "code": "unknown_op", "detail": "explode"}
