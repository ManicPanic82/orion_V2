"""Task engine: multi-step plans, deps, retries, budgets, 5 outcomes, restart."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from orion.config import OrionConfig
from orion.domain.models import Budgets
from orion.infrastructure.persistence.sqlite.event_journal import EventJournal
from orion.infrastructure.persistence.sqlite.migrations import migrate
from orion.infrastructure.persistence.sqlite.uow import UnitOfWork
from orion.resident.runtime import ResidentRuntime
from orion.resident.task_engine import StepSpec, TaskEngine
from orion.shared.enums import TaskState
from orion.shared.safety import SafetyLevel

pytestmark = pytest.mark.integration


@pytest.fixture
def engine_env(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[tuple[TaskEngine, ResidentRuntime]]:
    from orion.shared.phase_features import get_current_phase, set_current_phase

    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    db = tmp_path / "resident.db"
    migrate(db)
    previous = get_current_phase()
    set_current_phase(4)
    try:
        config = OrionConfig.model_validate({"backup": {"directory": str(tmp_path / "backups")}})
        runtime = ResidentRuntime(config, db, tmp_path / "stop.json", pipe_name="unused")
        assert runtime.safety_level >= SafetyLevel.FILE_GIT_WRITES
        engine = TaskEngine(runtime.db_path, runtime.gateway, runtime.verifiers)
        yield engine, runtime
    finally:
        set_current_phase(previous)


def _tasks(runtime: ResidentRuntime, objective_id: str):
    with UnitOfWork(runtime.db_path) as uow:
        return uow.list_tasks_by_objective(objective_id)


def test_verified_multi_step_with_dependency(
    engine_env: tuple[TaskEngine, ResidentRuntime], tmp_path: Path
):
    engine, runtime = engine_env
    first = tmp_path / "first"
    second = tmp_path / "second"
    first.mkdir()
    second.mkdir()
    (first / "a.txt").write_text("a", encoding="utf-8")
    (second / "b.txt").write_text("b", encoding="utf-8")

    report = engine.start(
        "Inspect two folders",
        str(tmp_path),
        [
            StepSpec(
                "inspect first", "workspace.inspect", {"path": str(first)}, "file_list_counts"
            ),
            StepSpec(
                "inspect second",
                "workspace.inspect",
                {"path": str(second)},
                "file_list_counts",
                depends_on=(0,),
            ),
        ],
    )
    assert report.outcome == "verified", report
    assert report.steps_run == 2
    tasks = _tasks(runtime, report.objective_id)
    assert {t.state for t in tasks} == {TaskState.COMPLETED}
    dependent = next(t for t in tasks if "second" in t.title)
    first_task = next(t for t in tasks if "first" in t.title)
    assert dependent.depends_on == [first_task.id]
    # Verifier lock: a task that ran keeps its bound verifier, locked.
    assert all(t.verifier_locked for t in tasks if t.verifier_id)
    assert {t.verifier_id for t in tasks} == {"file_list_counts"}


def test_multi_step_write_then_inspect(
    engine_env: tuple[TaskEngine, ResidentRuntime], tmp_path: Path
):
    engine, _runtime = engine_env
    target = tmp_path / "workspace" / "report.txt"
    target.parent.mkdir()
    report = engine.start(
        "Write a report then inspect the folder",
        str(target.parent),
        [
            StepSpec(
                "write report",
                "file.write",
                {"path": str(target), "content": "hello from the task engine"},
            ),
            StepSpec(
                "inspect folder",
                "workspace.inspect",
                {"path": str(target.parent)},
                "file_list_counts",
                depends_on=(0,),
            ),
        ],
    )
    assert report.outcome == "verified", report
    assert target.read_text(encoding="utf-8") == "hello from the task engine"


def test_unverified_outcome(engine_env: tuple[TaskEngine, ResidentRuntime], tmp_path: Path):
    from orion.application.cognitive.evaluator import ModelReviewEvaluator

    engine, runtime = engine_env
    engine.verifiers["model_review"] = ModelReviewEvaluator()
    workspace = tmp_path / "ws"
    workspace.mkdir()
    report = engine.start(
        "Review only",
        str(workspace),
        [StepSpec("model reviewed", "workspace.inspect", {"path": str(workspace)}, "model_review")],
    )
    assert report.outcome == "unverified", report
    assert {t.state for t in _tasks(runtime, report.objective_id)} == {
        TaskState.COMPLETED_UNVERIFIED
    }


def test_partial_outcome(engine_env: tuple[TaskEngine, ResidentRuntime], tmp_path: Path):
    engine, _runtime = engine_env
    workspace = tmp_path / "ws"
    workspace.mkdir()
    (workspace / "a.txt").write_text("a", encoding="utf-8")
    report = engine.start(
        "One good, one bad",
        str(workspace),
        [
            StepSpec("inspect", "workspace.inspect", {"path": str(workspace)}, "file_list_counts"),
            StepSpec("delete missing", "file.delete", {"path": str(tmp_path / "missing.txt")}),
        ],
        Budgets(max_retries_per_task=0),
    )
    assert report.outcome == "partial", report


def test_failed_outcome(engine_env: tuple[TaskEngine, ResidentRuntime], tmp_path: Path):
    engine, _runtime = engine_env
    report = engine.start(
        "Only bad",
        str(tmp_path),
        [StepSpec("delete missing", "file.delete", {"path": str(tmp_path / "missing.txt")})],
        Budgets(max_retries_per_task=0),
    )
    assert report.outcome == "failed", report


def test_blocked_outcome(engine_env: tuple[TaskEngine, ResidentRuntime], tmp_path: Path):
    engine, runtime = engine_env
    workspace = tmp_path / "ws"
    workspace.mkdir()
    report = engine.start(
        "Cannot verify",
        str(workspace),
        [StepSpec("inspect", "workspace.inspect", {"path": str(workspace)}, "missing_verifier")],
    )
    assert report.outcome == "blocked", report
    assert {t.state for t in _tasks(runtime, report.objective_id)} == {TaskState.BLOCKED}


def test_budget_max_steps_stops_a_looping_plan(
    engine_env: tuple[TaskEngine, ResidentRuntime], tmp_path: Path
):
    engine, _runtime = engine_env
    report = engine.start(
        "Loop forever on a bad step",
        str(tmp_path),
        [StepSpec("delete missing", "file.delete", {"path": str(tmp_path / "missing.txt")})],
        Budgets(max_steps=4, max_retries_per_task=100),
    )
    assert report.budget_exceeded == "max_steps", report
    assert report.steps_run == 4
    assert report.retries >= 1


def test_retry_budget_exhausts_without_max_steps(
    engine_env: tuple[TaskEngine, ResidentRuntime], tmp_path: Path
):
    engine, _runtime = engine_env
    report = engine.start(
        "Retry twice then fail",
        str(tmp_path),
        [StepSpec("delete missing", "file.delete", {"path": str(tmp_path / "missing.txt")})],
        Budgets(max_steps=50, max_retries_per_task=2),
    )
    assert report.budget_exceeded is None
    assert report.retries == 2
    assert report.outcome == "failed", report


def test_resume_recovers_running_task_and_completes(
    engine_env: tuple[TaskEngine, ResidentRuntime], tmp_path: Path
):
    engine, runtime = engine_env
    workspace = tmp_path / "ws"
    workspace.mkdir()
    (workspace / "a.txt").write_text("a", encoding="utf-8")
    (workspace / "b.txt").write_text("b", encoding="utf-8")

    objective = engine.create_objective(
        "Two steps",
        str(workspace),
        [
            StepSpec(
                "inspect a", "workspace.inspect", {"path": str(workspace)}, "file_list_counts"
            ),
            StepSpec(
                "inspect b", "workspace.inspect", {"path": str(workspace)}, "file_list_counts"
            ),
        ],
    )
    first = engine.run(objective.id, Budgets(max_steps=1))
    assert first.steps_run == 1

    # Simulate a crash while task 2 was running (persisted mid-flight state).
    with UnitOfWork(runtime.db_path) as uow, uow.transaction():
        tasks = uow.list_tasks_by_objective(objective.id)
        running = next(t for t in tasks if t.state == TaskState.READY)
        running.state = TaskState.RUNNING
        running.checkpoint = {"step": 2, "attempt": 0}
        uow.write_task(running)
        running_id = running.id

    fresh_engine = TaskEngine(runtime.db_path, runtime.gateway, runtime.verifiers)
    report = fresh_engine.resume(objective.id)
    assert report.outcome == "verified", report
    assert report.task_states[running_id] == TaskState.COMPLETED.value
    events = [e["event_type"] for e in EventJournal(runtime.db_path).since(0)]
    assert "TaskRecovered" in events


def test_resume_remaps_dependency_after_retry(
    engine_env: tuple[TaskEngine, ResidentRuntime], tmp_path: Path
):
    engine, runtime = engine_env
    workspace = tmp_path / "ws"
    workspace.mkdir()
    (workspace / "a.txt").write_text("a", encoding="utf-8")
    objective = engine.create_objective(
        "Dependent steps",
        str(workspace),
        [
            StepSpec("first", "workspace.inspect", {"path": str(workspace)}, "file_list_counts"),
            StepSpec(
                "second",
                "workspace.inspect",
                {"path": str(workspace)},
                "file_list_counts",
                depends_on=(0,),
            ),
        ],
    )
    tasks = _tasks(runtime, objective.id)
    original = next(t for t in tasks if t.title == "first")
    dependent = next(t for t in tasks if t.title == "second")
    # Simulate: original task failed, a retry superseded it, dependent still points at the old id.
    retry = type(original)(
        objective_id=original.objective_id,
        title=original.title,
        capability_id=original.capability_id,
        args=dict(original.args),
        verifier_id=original.verifier_id,
        attempt=1,
        supersedes=original.id,
        created_at=original.created_at,
        updated_at=original.updated_at,
    )
    retry.state = TaskState.READY
    with UnitOfWork(runtime.db_path) as uow, uow.transaction():
        original.state = TaskState.FAILED
        uow.write_task(original)
        uow.write_task(retry)
        uow.write_task(dependent)

    fresh = TaskEngine(runtime.db_path, runtime.gateway, runtime.verifiers)
    report = fresh.resume(objective.id)
    assert report.outcome == "verified", report
    remapped = next(t for t in _tasks(runtime, objective.id) if t.id == dependent.id)
    assert retry.id in remapped.depends_on
    assert original.id not in remapped.depends_on


def test_engine_records_experience_after_run(
    engine_env: tuple[TaskEngine, ResidentRuntime], tmp_path: Path
) -> None:
    from orion.infrastructure.persistence.sqlite.experiences import ExperienceStore

    engine, runtime = engine_env
    workspace = tmp_path / "ws"
    workspace.mkdir()
    (workspace / "a.txt").write_text("a", encoding="utf-8")
    report = engine.start(
        "Inspect",
        str(workspace),
        [StepSpec("inspect", "workspace.inspect", {"path": str(workspace)}, "file_list_counts")],
    )
    assert report.outcome == "verified"
    recent = ExperienceStore(runtime.db_path).recent()
    assert recent and recent[0].outcome == "verified"
    assert recent[0].task_id == report.objective_id
