"""Resident runtime: control ops, job execution, pause/resume, resync, shutdown."""

from __future__ import annotations

import os
import threading
import time
import uuid
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from orion.config import OrionConfig
from orion.infrastructure.ipc.session import open_session
from orion.infrastructure.persistence.sqlite.migrations import migrate
from orion.resident.runtime import ResidentRuntime

pytestmark = pytest.mark.integration

KEY = b"k" * 16


def _wait_until(predicate: Callable[[], Any | None], timeout: float = 10.0) -> Any:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = predicate()
        if value:
            return value
        time.sleep(0.1)
    raise AssertionError("condition not met in time")


def _events_since(pipe_name: str, seq: int) -> list[dict[str, Any]]:
    response = _request(pipe_name, {"op": "events", "seq": seq})
    events: list[dict[str, Any]] = response["events"]
    return events


def _try_status(pipe_name: str) -> dict[str, Any] | None:
    try:
        with open_session(pipe_name, timeout_s=0.5, install_key=KEY) as client:
            client.send({"op": "status"})
            return client.recv()
    except Exception:
        return None


@pytest.fixture
def runtime_env(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[tuple[ResidentRuntime, str, Path]]:
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))  # install.key lives here
    db = tmp_path / "resident.db"
    migrate(db)
    pipe_name = f"orion-rt-{uuid.uuid4().hex[:8]}"
    runtime = ResidentRuntime(
        OrionConfig(),
        db,
        tmp_path / "stop-state.json",
        pipe_name=pipe_name,
        install_key=KEY,
    )
    thread = threading.Thread(target=runtime.run, daemon=True)
    thread.start()
    _wait_until(lambda: _try_status(pipe_name))
    yield runtime, pipe_name, db
    if thread.is_alive():
        try:
            with open_session(pipe_name, timeout_s=2.0, install_key=KEY) as client:
                client.send({"op": "shutdown"})
                client.recv()
        except Exception:
            pass
    thread.join(timeout=10)
    assert not thread.is_alive()


def _request(pipe_name: str, message: dict[str, Any]) -> dict[str, Any]:
    with open_session(pipe_name, timeout_s=5.0, install_key=KEY) as client:
        client.send(message)
        response: dict[str, Any] = client.recv()
        return response


def _job_done(runtime: ResidentRuntime, job_id: str) -> bool:
    record = runtime.scheduler.get(job_id)
    return record is not None and record.status == "done"


def test_status_and_health(runtime_env: tuple[ResidentRuntime, str, Path]) -> None:
    _runtime, pipe_name, _db = runtime_env
    status = _request(pipe_name, {"op": "status"})
    assert status["ok"] is True
    assert status["pid"] == os.getpid()
    assert status["paused"] is False
    assert status["schema_version"] >= 5
    assert "sqlite_version" in status
    health = _request(pipe_name, {"op": "health"})
    assert health["ok"] is True
    assert health["sqlite_ok"] is True
    assert health["loop_alive"] is True


def test_noop_job_runs_and_records_event(runtime_env: tuple[ResidentRuntime, str, Path]) -> None:
    runtime, pipe_name, _db = runtime_env
    job = runtime.scheduler.schedule("noop", run_at=time.time() - 1, payload={"x": 1})
    _wait_until(lambda: _job_done(runtime, job.id))
    events = _request(pipe_name, {"op": "events", "seq": 0, "limit": 500})["events"]
    types = [e["event_type"] for e in events]
    assert "RuntimeStarted" in types
    assert "JobSucceeded" in types


def test_capability_job_runs_through_worker(runtime_env: tuple[ResidentRuntime, str, Path]) -> None:
    runtime, _pipe_name, _db = runtime_env
    job = runtime.scheduler.schedule(
        "run_capability",
        run_at=time.time() - 1,
        payload={
            "entrypoint": "workspace_inspect:main",
            "args": {"path": str(Path(__file__).resolve().parents[2] / "src"), "max_depth": 2},
        },
    )
    _wait_until(lambda: _job_done(runtime, job.id), timeout=30.0)
    record = runtime.scheduler.get(job.id)
    assert record.last_error is None


def test_pause_holds_jobs_until_resume(runtime_env: tuple[ResidentRuntime, str, Path]) -> None:
    runtime, pipe_name, _db = runtime_env
    assert _request(pipe_name, {"op": "pause"})["paused"] is True
    job = runtime.scheduler.schedule("noop", run_at=time.time() - 1)
    time.sleep(0.7)
    assert runtime.scheduler.get(job.id).status == "pending"
    assert _request(pipe_name, {"op": "resume"})["paused"] is False
    _wait_until(lambda: _job_done(runtime, job.id))


def test_stop_persists_blocks_and_resume_clears(
    runtime_env: tuple[ResidentRuntime, str, Path],
) -> None:
    runtime, pipe_name, _db = runtime_env
    response = _request(pipe_name, {"op": "stop"})
    assert response["ok"] is True
    assert runtime.stop.is_stopped()
    status = _request(pipe_name, {"op": "status"})
    assert status["stopped"] is True
    assert status["paused"] is True

    job = runtime.scheduler.schedule("noop", run_at=time.time() - 1)
    time.sleep(0.7)
    assert runtime.scheduler.get(job.id).status == "pending"

    assert _request(pipe_name, {"op": "resume"})["stopped"] is False
    _wait_until(lambda: _job_done(runtime, job.id))


def test_reconnect_resyncs_from_last_seq(runtime_env: tuple[ResidentRuntime, str, Path]) -> None:
    runtime, pipe_name, _db = runtime_env
    last_seq = _request(pipe_name, {"op": "status"})["last_event_seq"]
    # Reconnect like a UI restarting: nothing new since its last seq.
    assert _request(pipe_name, {"op": "events", "seq": last_seq})["events"] == []

    runtime.scheduler.schedule("noop", run_at=time.time() - 1)
    new_events = _wait_until(lambda: _events_since(pipe_name, last_seq) or None)
    assert any(e["event_type"] == "JobSucceeded" for e in new_events)


def test_shutdown_ends_the_loop(runtime_env: tuple[ResidentRuntime, str, Path]) -> None:
    _runtime, pipe_name, _db = runtime_env
    assert _request(pipe_name, {"op": "shutdown"})["ok"] is True
    # The fixture teardown joins the thread and asserts it exited.
