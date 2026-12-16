"""Resident runtime: control ops, job execution, pause/resume, resync, shutdown."""

from __future__ import annotations

import asyncio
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
from tests.fakes.fake_model import FakeModelProvider

pytestmark = pytest.mark.integration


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
        with open_session(pipe_name, timeout_s=0.5) as client:
            client.send({"op": "status"})
            return client.recv()
    except Exception:
        return None


@pytest.fixture
def runtime_env(
    request: pytest.FixtureRequest, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[tuple[ResidentRuntime, str, Path]]:
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))  # install.key lives here
    db = tmp_path / "resident.db"
    migrate(db)
    pipe_name = f"orion-rt-{uuid.uuid4().hex[:8]}"
    kwargs = dict(getattr(request, "param", None) or {})
    overrides = kwargs.pop("config_overrides", None)
    config = OrionConfig.model_validate(overrides) if overrides else OrionConfig()
    runtime = ResidentRuntime(
        config,
        db,
        tmp_path / "stop-state.json",
        pipe_name=pipe_name,
        **kwargs,
    )
    thread = threading.Thread(target=runtime.run, daemon=True)
    thread.start()
    _wait_until(lambda: _try_status(pipe_name))
    yield runtime, pipe_name, db
    if thread.is_alive():
        try:
            with open_session(pipe_name, timeout_s=2.0) as client:
                client.send({"op": "shutdown"})
                client.recv()
        except Exception:
            pass
    thread.join(timeout=10)
    assert not thread.is_alive()


def _request(pipe_name: str, message: dict[str, Any]) -> dict[str, Any]:
    with open_session(pipe_name, timeout_s=5.0) as client:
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
    # Restart equivalent: a fresh controller reads the persisted state.
    from orion.supervisor.stop_controller import StopController

    assert StopController(runtime.stop_state_path).is_stopped()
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


def test_ui_reconnect_resyncs_accurately(runtime_env: tuple[ResidentRuntime, str, Path]) -> None:
    """Close/reopen E2E: the UI resyncs from its cursor; work never stops."""
    from orion.ui.resident_client import ResidentMonitor

    runtime, pipe_name, _db = runtime_env
    monitor = ResidentMonitor(pipe_name=pipe_name)
    first = monitor.poll()
    assert first.connected is True
    assert first.status is not None
    assert first.events  # RuntimeStarted at least
    cursor = monitor.last_seq
    assert cursor > 0

    # Nothing new: next poll returns no events and the cursor is stable.
    second = monitor.poll()
    assert second.connected is True
    assert second.events == []
    assert monitor.last_seq == cursor

    # The UI "closes"; work continues in the resident.
    job = runtime.scheduler.schedule("noop", run_at=time.time() - 1)
    _wait_until(lambda: _job_done(runtime, job.id))

    # "Reopen" from the old cursor: the missed event is delivered.
    reopened = ResidentMonitor(pipe_name=pipe_name)
    reopened.last_seq = cursor
    third = reopened.poll()
    assert third.connected is True
    assert any(e["event_type"] == "JobSucceeded" for e in third.events)


@pytest.mark.parametrize("runtime_env", [{"worker_module_root": "tests.fakes"}], indirect=True)
def test_stay_awake_held_while_work_runs_and_released(
    runtime_env: tuple[ResidentRuntime, str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(Path(__file__).resolve().parents[2])
    runtime, pipe_name, _db = runtime_env
    assert _request(pipe_name, {"op": "status"})["stay_awake"] is False

    job = runtime.scheduler.schedule(
        "run_capability",
        run_at=time.time() - 1,
        payload={"entrypoint": "slow_worker:main", "args": {"seconds": 3}},
    )
    _wait_until(lambda: _request(pipe_name, {"op": "status"})["stay_awake"] is True)
    _wait_until(lambda: _request(pipe_name, {"op": "status"})["stay_awake"] is False, timeout=30)
    assert runtime.scheduler.get(job.id).status == "done"


def test_notifications_for_done_stuck_and_needs_you(
    runtime_env: tuple[ResidentRuntime, str, Path],
) -> None:
    runtime, pipe_name, _db = runtime_env
    done = runtime.scheduler.schedule("noop", run_at=time.time() - 1)
    _wait_until(lambda: _job_done(runtime, done.id))
    stuck = runtime.scheduler.schedule("run_capability", run_at=time.time() - 1, payload={})
    _wait_until(lambda: runtime.scheduler.get(stuck.id).status == "failed")
    assert _request(pipe_name, {"op": "notify", "kind": "needs_you", "title": "Approve?"})["ok"]

    events = _events_since(pipe_name, 0)
    kinds = {e["notification_kind"] for e in events if e["event_type"] == "Notification"}
    assert {"done", "stuck", "needs_you"} <= kinds


def test_low_battery_pauses_the_runtime(
    runtime_env: tuple[ResidentRuntime, str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    _runtime, pipe_name, _db = runtime_env
    monkeypatch.setattr("orion.resident.runtime.is_low_battery", lambda: True)
    # Wait on the durable event, not just the flag: the flag is set before
    # the event commits, so polling status alone can race the journal write.
    _wait_until(
        lambda: any(
            e["event_type"] == "RuntimePaused" and e["payload"].get("reason") == "low_battery"
            for e in _events_since(pipe_name, 0)
        )
    )
    assert _request(pipe_name, {"op": "status"})["paused"] is True


# ── chat (Phase 2) ───────────────────────────────────────────────────


class SlowModel:
    """Streams tokens slowly so a cancel can land mid-generation."""

    def __init__(self) -> None:
        self.cancelled: str | None = None

    def name(self) -> str:
        return "slow"

    def health(self):
        from orion.application.ports.model import HealthStatus

        return HealthStatus(healthy=True, model_loaded=True, device="gpu")

    def inventory(self):
        return []

    async def generate(self, req):
        from orion.application.ports.model import ModelChunk

        for i in range(200):
            await asyncio.sleep(0.02)
            yield ModelChunk(kind="delta", text=f"t{i}")

    async def cancel(self, request_id: str) -> None:
        self.cancelled = request_id

    def close(self) -> None:
        pass


def _chat(
    pipe_name: str,
    message: str,
    conversation_id: str | None = None,
    cancel_after_chunks: int | None = None,
) -> tuple[list[dict[str, Any]], list[str], dict[str, Any]]:
    """Drive one poll-based chat turn. Returns (polls, chunks, final_poll)."""
    request_id = uuid.uuid4().hex
    start = _request(
        pipe_name,
        {
            "op": "chat_start",
            "request_id": request_id,
            "conversation_id": conversation_id,
            "message": message,
        },
    )
    assert start["ok"] is True, start
    cursor = 0
    chunks: list[str] = []
    polls: list[dict[str, Any]] = []
    sent_cancel = False
    while True:
        frame = _request(pipe_name, {"op": "chat_poll", "request_id": request_id, "cursor": cursor})
        polls.append(frame)
        chunks.extend(frame["chunks"])
        cursor = frame["cursor"]
        if (
            cancel_after_chunks is not None
            and not sent_cancel
            and len(chunks) >= cancel_after_chunks
            and frame["state"] == "running"
        ):
            assert _request(pipe_name, {"op": "cancel", "request_id": request_id})["ok"] is True
            sent_cancel = True
        if frame["state"] != "running":
            return polls, chunks, frame
        time.sleep(0.05)


@pytest.mark.parametrize("runtime_env", [{"model": FakeModelProvider()}], indirect=True)
def test_chat_streams_and_persists(runtime_env: tuple[ResidentRuntime, str, Path]) -> None:
    runtime, pipe_name, _db = runtime_env
    _polls, chunks, final = _chat(pipe_name, "hello orion")
    assert final["state"] == "done"
    assert "".join(chunks) == "fake response"
    messages = runtime.conversations.messages(final["conversation_id"])
    assert [(m.role, m.content) for m in messages] == [
        ("user", "hello orion"),
        ("assistant", "fake response"),
    ]


@pytest.mark.parametrize("runtime_env", [{"model": FakeModelProvider()}], indirect=True)
def test_chat_history_is_restored_into_the_next_request(
    runtime_env: tuple[ResidentRuntime, str, Path],
) -> None:
    runtime, pipe_name, _db = runtime_env
    _polls, _chunks, first = _chat(pipe_name, "first question")
    _chat(pipe_name, "second question", conversation_id=first["conversation_id"])
    assert len(runtime.model.calls) == 2  # type: ignore[union-attr]
    roles = [m.role for m in runtime.model.calls[1].messages]  # type: ignore[union-attr]
    assert roles == ["system", "user", "assistant", "user"]


@pytest.mark.parametrize("runtime_env", [{"model": SlowModel()}], indirect=True)
def test_chat_cancel_stops_generation(runtime_env: tuple[ResidentRuntime, str, Path]) -> None:
    runtime, pipe_name, _db = runtime_env
    _polls, _chunks, final = _chat(pipe_name, "count forever", cancel_after_chunks=2)
    assert final["state"] == "cancelled"
    # The cancelled reply is persisted with an explicit marker, never lost silently.
    stored = runtime.conversations.messages(runtime.conversations.list_conversations()[0].id)
    assert stored[-1].role == "assistant"
    assert "[cancelled]" in stored[-1].content


def test_chat_without_model_is_usable_but_reports_no_model(
    runtime_env: tuple[ResidentRuntime, str, Path],
) -> None:
    _runtime, pipe_name, _db = runtime_env
    _polls, _chunks, final = _chat(pipe_name, "hello?")
    assert final["state"] == "error"
    assert "no model provider" in final["error"]
    # The resident still answers control ops (app usable without inference).
    assert _request(pipe_name, {"op": "status"})["ok"] is True


@pytest.mark.parametrize("runtime_env", [{"model": FakeModelProvider()}], indirect=True)
def test_chat_while_paused_is_refused(runtime_env: tuple[ResidentRuntime, str, Path]) -> None:
    _runtime, pipe_name, _db = runtime_env
    _request(pipe_name, {"op": "pause"})
    _polls, _chunks, final = _chat(pipe_name, "hello?")
    assert final["state"] == "error"
    assert "paused or stopped" in final["error"]


@pytest.mark.parametrize("runtime_env", [{"model": FakeModelProvider()}], indirect=True)
def test_conversation_list_and_messages_ops(
    runtime_env: tuple[ResidentRuntime, str, Path],
) -> None:
    _runtime, pipe_name, _db = runtime_env
    _polls, _chunks, done = _chat(pipe_name, "remember this")
    listing = _request(pipe_name, {"op": "conversations"})
    assert listing["ok"] is True
    assert listing["conversations"][0]["id"] == done["conversation_id"]
    history = _request(pipe_name, {"op": "conversation", "id": done["conversation_id"]})
    assert [m["role"] for m in history["messages"]] == ["user", "assistant"]
    assert _request(pipe_name, {"op": "conversation", "id": "cnv_missing"})["ok"] is False


# ── objective vertical slice (Phase 3) ──────────────────────────────


def test_objective_vertical_slice(runtime_env: tuple[ResidentRuntime, str, Path]) -> None:
    from orion.infrastructure.persistence.sqlite.uow import UnitOfWork

    _runtime, pipe_name, db = runtime_env
    workspace = Path(__file__).resolve().parents[2] / "src" / "orion"
    response = _request(
        pipe_name,
        {
            "op": "objective_start",
            "intent": "Inspect the orion package",
            "workspace": str(workspace),
        },
    )
    assert response["ok"] is True, response
    assert response["passed"] is True
    assert response["final_state"] == "completed"
    with UnitOfWork(db) as uow:
        record = uow.read_action(response["action_id"])
    assert record is not None
    assert record.status.value == "succeeded"
    types = [e["event_type"] for e in _events_since(pipe_name, 0)]
    for expected in (
        "ObjectiveCreated",
        "PlanCreated",
        "JobBriefPosted",
        "ActionRecorded",
        "VerificationReported",
    ):
        assert expected in types


def test_objective_missing_workspace_reports_error(
    runtime_env: tuple[ResidentRuntime, str, Path],
) -> None:
    _runtime, pipe_name, _db = runtime_env
    response = _request(
        pipe_name,
        {"op": "objective_start", "intent": "Inspect", "workspace": "Z:\\does\\not\\exist"},
    )
    assert response["ok"] is False
    assert "Workspace not found" in response["error"]


def test_objective_refused_after_stop(runtime_env: tuple[ResidentRuntime, str, Path]) -> None:
    _runtime, pipe_name, _db = runtime_env
    _request(pipe_name, {"op": "stop"})
    workspace = Path(__file__).resolve().parents[2] / "src" / "orion"
    response = _request(
        pipe_name,
        {"op": "objective_start", "intent": "Inspect", "workspace": str(workspace)},
    )
    assert response["ok"] is True
    assert response["passed"] is False
    assert response["final_state"] == "failed"


def test_supervisor_stop_acks_cooperatively(
    runtime_env: tuple[ResidentRuntime, str, Path],
) -> None:
    from orion.supervisor.stop import stop_resident

    runtime, pipe_name, _db = runtime_env
    outcome = stop_resident(
        stop_controller=runtime.stop, resident=None, pipe_name=pipe_name, ack_timeout_s=1.0
    )
    assert outcome["acked"] is True
    assert outcome["terminated"] is False
    assert outcome["within_2s"] is True
    assert runtime.stop.is_stopped()


def test_objective_run_op_multi_step(runtime_env: tuple[ResidentRuntime, str, Path]) -> None:
    _runtime, pipe_name, _db = runtime_env
    workspace = Path(__file__).resolve().parents[2] / "src" / "orion"
    response = _request(
        pipe_name,
        {
            "op": "objective_run",
            "intent": "Inspect twice",
            "workspace": str(workspace),
            "steps": [
                {
                    "title": "inspect",
                    "capability_id": "workspace.inspect",
                    "args": {"path": str(workspace), "max_depth": 32},
                    "verifier_id": "file_list_counts",
                },
                {
                    "title": "inspect again",
                    "capability_id": "workspace.inspect",
                    "args": {"path": str(workspace), "max_depth": 32},
                    "verifier_id": "file_list_counts",
                    "depends_on": [0],
                },
            ],
        },
    )
    assert response["ok"] is True, response
    assert response["outcome"] == "verified"
    assert response["steps_run"] == 2


def test_notes_ops(runtime_env: tuple[ResidentRuntime, str, Path]) -> None:
    _runtime, pipe_name, _db = runtime_env
    added = _request(
        pipe_name, {"op": "notes_add", "objective_id": "obj_x", "content": "remember this"}
    )
    assert added["ok"] is True
    listed = _request(pipe_name, {"op": "notes_list", "objective_id": "obj_x"})
    assert [note["content"] for note in listed["notes"]] == ["remember this"]
    assert _request(pipe_name, {"op": "notes_add", "content": "   "})["ok"] is False


def test_memory_and_skill_ops(runtime_env: tuple[ResidentRuntime, str, Path]) -> None:
    _runtime, pipe_name, _db = runtime_env
    added = _request(
        pipe_name,
        {
            "op": "memory",
            "action": "add",
            "kind": "project",
            "source": "user",
            "content": "the deploy uses Jenkins",
        },
    )
    assert added["ok"] is True, added
    search = _request(pipe_name, {"op": "memory", "action": "search", "query": "Jenkins deploy"})
    assert search["hits"], search
    contradiction = _request(
        pipe_name,
        {
            "op": "memory",
            "action": "add",
            "kind": "project",
            "source": "user",
            "content": "the deploy does not use Jenkins",
        },
    )
    assert contradiction["contradictions"], contradiction
    assert _request(pipe_name, {"op": "memory", "action": "export"})["records"]

    saved = _request(
        pipe_name, {"op": "skill", "action": "save", "name": "demo-skill", "content": "v1"}
    )
    assert saved["ok"] is True and saved["version"] == 1
    rolled = _request(
        pipe_name, {"op": "skill", "action": "rollback", "name": "demo-skill", "version": 1}
    )
    assert rolled["ok"] is True and rolled["version"] == 2

    missing = _request(pipe_name, {"op": "memory", "action": "confirm", "id": "missing"})
    assert missing["ok"] is False


def test_document_and_experience_ops(
    runtime_env: tuple[ResidentRuntime, str, Path], tmp_path: Path
) -> None:
    _runtime, pipe_name, _db = runtime_env
    doc = tmp_path / "readme.txt"
    doc.write_text("unique zebra documentation about pipes", encoding="utf-8")
    indexed = _request(pipe_name, {"op": "document", "action": "index", "path": str(doc)})
    assert indexed["ok"] is True, indexed
    found = _request(pipe_name, {"op": "document", "action": "search", "query": "zebra"})
    assert found["hits"], found
    listed = _request(pipe_name, {"op": "document", "action": "list"})
    assert len(listed["documents"]) == 1
    experiences = _request(pipe_name, {"op": "experience", "action": "list"})
    assert experiences["ok"] is True


def test_models_ops_profile_route_decisions(
    runtime_env: tuple[ResidentRuntime, str, Path],
) -> None:
    _runtime, pipe_name, _db = runtime_env
    primary = "orion-heretic-q4km"  # config default
    added = _request(
        pipe_name,
        {
            "op": "models",
            "action": "profile_upsert",
            "model_id": primary,
            "task_kind": "J1",
            "correct_capability_rate": 1.0,
            "first_token_ms": 250,
            "tool_call_valid_rate": 1.0,
        },
    )
    assert added["ok"] is True and added["profile"]["measured_at"]
    specialist = _request(
        pipe_name,
        {
            "op": "models",
            "action": "profile_upsert",
            "model_id": "specialist",
            "task_kind": "J1",
            "correct_capability_rate": 0.6,
            "first_token_ms": 200,
        },
    )
    assert specialist["ok"] is True

    routed = _request(pipe_name, {"op": "models", "action": "route", "task_kind": "J1"})
    assert routed["decision"]["chosen_model"] == primary
    assert "does not justify" in routed["decision"]["reason"]
    decisions = _request(pipe_name, {"op": "models", "action": "decisions"})
    assert decisions["decisions"][0]["task_kind"] == "J1"
    resources = _request(pipe_name, {"op": "models", "action": "resources"})
    assert resources["ok"] is True
    assert resources["resources"]["mode"] in ("full", "reduced_context", "no_model")
    invalid = _request(pipe_name, {"op": "models", "action": "profile_upsert"})
    assert invalid["ok"] is False


@pytest.mark.parametrize(
    "runtime_env",
    [
        {
            "config_overrides": {
                "proactive": {
                    "enabled": True,
                    "categories": ["insight"],
                    "max_per_hour": 2,
                    "max_per_day": 5,
                    "dedup_window_s": 3600,
                }
            }
        }
    ],
    indirect=True,
)
def test_proactive_storm_is_bounded_and_one_pause_stops_it(
    runtime_env: tuple[ResidentRuntime, str, Path],
) -> None:
    _runtime, pipe_name, _db = runtime_env
    allowed = 0
    for index in range(20):
        response = _request(
            pipe_name,
            {
                "op": "proactive",
                "action": "propose",
                "category": "insight",
                "subject": f"subject {index}",
                "title": "Suggestion",
            },
        )
        allowed += 1 if response.get("allowed") else 0
    assert allowed == 2  # hourly budget bounds the storm

    assert _request(pipe_name, {"op": "proactive", "action": "pause"})["paused"] is True
    blocked = _request(
        pipe_name,
        {
            "op": "proactive",
            "action": "propose",
            "category": "insight",
            "subject": "after pause",
            "title": "x",
        },
    )
    assert blocked["allowed"] is False
    assert "paused" in blocked["reason"]
    assert _request(pipe_name, {"op": "proactive", "action": "resume"})["paused"] is False

    # Each allowed proposal produced exactly one needs_you notification.
    events = _events_since(pipe_name, 0)
    notifications = [
        e
        for e in events
        if e["event_type"] == "Notification" and e["notification_kind"] == "needs_you"
    ]
    assert len(notifications) == 2


def test_proactive_disabled_by_default(runtime_env: tuple[ResidentRuntime, str, Path]) -> None:
    _runtime, pipe_name, _db = runtime_env
    response = _request(
        pipe_name,
        {
            "op": "proactive",
            "action": "propose",
            "category": "insight",
            "subject": "anything",
            "title": "Suggestion",
        },
    )
    assert response["allowed"] is False
    assert "disabled" in response["reason"]


def test_scheduled_proactive_proposal_is_policy_bounded(
    runtime_env: tuple[ResidentRuntime, str, Path],
) -> None:
    import time as _time

    runtime, _pipe_name, _db = runtime_env
    job = runtime.scheduler.schedule(
        "proactive_proposal",
        run_at=_time.time() - 1,
        payload={"category": "insight", "subject": "scheduled", "title": "Check-in"},
    )
    import time as time_module

    deadline = time_module.monotonic() + 10
    while time_module.monotonic() < deadline:
        if runtime.scheduler.get(job.id).status == "done":
            break
        time_module.sleep(0.1)
    assert runtime.scheduler.get(job.id).status == "done"
