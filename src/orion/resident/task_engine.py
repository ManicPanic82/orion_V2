"""TaskEngine — multi-step objective execution (Phase 4).

Executes a dependency-ordered plan through the Action Gateway with:

- persisted transitions for every task (SQLite is authoritative);
- checkpoints (step index + attempt) written before each dispatch;
- bounded retries where a retry is a NEW task that supersedes the old one
  (dependents are re-pointed at it);
- budget enforcement (time, max steps, retries per task) that stops a
  looping plan;
- restart recovery: RUNNING/VERIFYING tasks return to READY and superseded
  dependencies are remapped before execution continues;
- five outcomes: verified / unverified / partial / failed / blocked.

The engine is single-writer (it runs on the resident) and every transition
is a durable event.
"""

from __future__ import annotations

import time
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from orion.application.gateway.action_gateway import ActionGateway
from orion.domain.models import (
    Budgets,
    DomainEvent,
    Objective,
    Plan,
    PlanStep,
    Task,
    VerificationContext,
    VerificationResult,
)
from orion.domain.task_machine import transition
from orion.infrastructure.persistence.sqlite.uow import UnitOfWork
from orion.shared.enums import SourceLabel, TaskState, VerificationLevel
from orion.verifiers.base import Verifier

OUTCOME_VERIFIED = "verified"
OUTCOME_UNVERIFIED = "unverified"
OUTCOME_PARTIAL = "partial"
OUTCOME_FAILED = "failed"
OUTCOME_BLOCKED = "blocked"

_COMPLETED_STATES = (TaskState.COMPLETED, TaskState.COMPLETED_UNVERIFIED)


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


@dataclass(frozen=True)
class StepSpec:
    """One planned step: what to run, on what, and how it is verified."""

    title: str
    capability_id: str
    args: dict[str, Any] = field(default_factory=dict)
    verifier_id: str | None = None
    depends_on: tuple[int, ...] = ()


@dataclass
class ObjectiveReport:
    objective_id: str
    outcome: str
    task_states: dict[str, str]
    steps_run: int
    retries: int
    elapsed_s: float
    budget_exceeded: str | None = None


class TaskEngine:
    def __init__(
        self,
        db_path: Path,
        gateway: ActionGateway,
        verifiers: dict[str, Verifier],
        stop_check: Any = None,
    ) -> None:
        self.db_path = db_path
        self.gateway = gateway
        self.verifiers = verifiers
        self._stop_check = stop_check or (lambda: False)
        self._tasks: list[Task] = []
        self._budgets = Budgets()
        self._workspace = ""
        self._steps_run = 0
        self._retries = 0
        self._budget_exceeded: str | None = None
        self._started = 0.0

    # ── objective creation ───────────────────────────────────────────
    def create_objective(
        self,
        intent_text: str,
        workspace: str,
        steps: list[StepSpec],
        budgets: Budgets | None = None,
    ) -> Objective:
        if not steps:
            raise ValueError("A plan needs at least one step")
        now = _now_iso()
        objective = Objective(
            intent_text=intent_text.strip(),
            constraints={"workspace": str(Path(workspace).resolve())},
            budgets=asdict(budgets) if budgets is not None else {},
            created_at=now,
            updated_at=now,
        )
        plan = Plan(
            id=f"plan_{objective.id}",
            objective_id=objective.id,
            steps=[
                PlanStep(
                    title=step.title,
                    verifier_id=step.verifier_id,
                    depends_on=[str(i) for i in step.depends_on],
                )
                for step in steps
            ],
            verifier_binding={
                str(i): step.verifier_id for i, step in enumerate(steps) if step.verifier_id
            },
            created_at=now,
            updated_at=now,
        )
        objective.plan_ref = plan.id
        tasks: list[Task] = []
        for step in steps:
            tasks.append(
                Task(
                    objective_id=objective.id,
                    title=step.title,
                    capability_id=step.capability_id,
                    args=dict(step.args),
                    verifier_id=step.verifier_id,
                    created_at=now,
                    updated_at=now,
                )
            )
        for index, step in enumerate(steps):
            tasks[index].depends_on = [tasks[dep].id for dep in step.depends_on]

        with UnitOfWork(self.db_path) as uow, uow.transaction():
            uow.write_objective(objective)
            uow.write_plan(plan)
            for task in tasks:
                task.state = transition(task.state, "accept")
                task.state = transition(task.state, "start_planning")
                task.state = transition(task.state, "plan_ready")
                uow.write_task(task)
            uow.write_events(
                [
                    self._event(
                        "ObjectiveCreated", "objective", objective.id, {"intent": intent_text}
                    ),
                    self._event(
                        "PlanCreated", "objective", plan.id, {"steps": [s.title for s in steps]}
                    ),
                    self._event(
                        "JobBriefPosted",
                        "objective",
                        objective.id,
                        {
                            "objective_id": objective.id,
                            "plan": [s.title for s in steps],
                            "expected_changes": [],
                            "limits": {"workspace": str(objective.constraints["workspace"])},
                        },
                    ),
                ]
            )
        return objective

    # ── execution ────────────────────────────────────────────────────
    def start(
        self,
        intent_text: str,
        workspace: str,
        steps: list[StepSpec],
        budgets: Budgets | None = None,
    ) -> ObjectiveReport:
        objective = self.create_objective(intent_text, workspace, steps, budgets)
        return self.run(objective.id, budgets)

    def run(self, objective_id: str, budgets: Budgets | None = None) -> ObjectiveReport:
        self._budgets = budgets or Budgets()
        self._steps_run = 0
        self._retries = 0
        self._budget_exceeded = None
        self._started = time.monotonic()
        self._load(objective_id)

        while True:
            reason = self._budget_reason()
            if reason:
                self._budget_exceeded = reason
                break
            if self._stop_check():
                self._budget_exceeded = "stopped"
                break
            ready = self._ready_task()
            if ready is None:
                break
            self._execute(ready)

        report = self._report(objective_id)
        if self._budget_exceeded:
            self._emit_finish(objective_id, report.outcome, self._budget_exceeded)
        self._record_experience(objective_id, report)
        return report

    def _record_experience(self, objective_id: str, report: ObjectiveReport) -> None:
        from orion.infrastructure.persistence.sqlite.experiences import ExperienceStore

        ExperienceStore(self.db_path).record(
            summary=f"objective {objective_id}: {report.outcome}",
            outcome=report.outcome,
            task_id=objective_id,
            details={
                "task_states": report.task_states,
                "steps_run": report.steps_run,
                "retries": report.retries,
                "budget_exceeded": report.budget_exceeded,
            },
        )

    def resume(self, objective_id: str) -> ObjectiveReport:
        """Recover a crashed run, then continue the objective."""
        self._load(objective_id)
        self._recover()
        return self.run(objective_id, self._budgets)

    # ── internals ───────────────────────────────────────────────────
    def _load(self, objective_id: str) -> None:
        with UnitOfWork(self.db_path) as uow:
            objective = uow.read_objective(objective_id)
            tasks = uow.list_tasks_by_objective(objective_id)
        if objective is None:
            raise KeyError(f"Unknown objective: {objective_id}")
        self._objective = objective
        self._workspace = str(objective.constraints.get("workspace", ""))
        if objective.budgets:
            self._budgets = Budgets(**objective.budgets)
        self._tasks = tasks

    def _persist_task(self, task: Task, event_type: str = "TaskStateChanged") -> None:
        task.updated_at = _now_iso()
        with UnitOfWork(self.db_path) as uow, uow.transaction():
            uow.write_task(task)
            uow.write_events(
                [
                    self._event(
                        event_type,
                        "task",
                        task.id,
                        {
                            "task_id": task.id,
                            "objective_id": task.objective_id,
                            "new_state": task.state.value,
                            "attempt": task.attempt,
                            "checkpoint": task.checkpoint,
                        },
                    )
                ]
            )

    def _ready_task(self) -> Task | None:
        by_id = {task.id: task for task in self._tasks}
        for task in sorted(self._tasks, key=lambda t: t.created_at):
            if task.state != TaskState.READY:
                continue
            deps = [by_id.get(dep) for dep in task.depends_on]
            if any(dep is None for dep in deps):
                continue
            resolved = [dep for dep in deps if dep is not None]
            if all(dep.state in _COMPLETED_STATES for dep in resolved):
                return task
            if any(
                dep.state.is_terminal and dep.state not in _COMPLETED_STATES for dep in resolved
            ):
                # The machine has no READY->BLOCKED edge: enter RUNNING, then
                # block without dispatching (the dependency did not complete).
                task.state = transition(task.state, "start")
                task.state = transition(task.state, "block")
                task.result = {"blocked": "dependency did not complete"}
                self._persist_task(task)
        return None

    def _budget_reason(self) -> str | None:
        if self._steps_run >= self._budgets.max_steps:
            return "max_steps"
        if time.monotonic() - self._started > self._budgets.time_budget_s:
            return "time_budget"
        return None

    def _execute(self, task: Task) -> None:
        self._steps_run += 1
        task.verifier_locked = task.verifier_locked or task.verifier_id is not None
        task.checkpoint = {"step": self._steps_run, "attempt": task.attempt}
        task.state = transition(task.state, "start")
        self._persist_task(task)
        if task.verifier_id and task.verifier_id not in self.verifiers:
            # Cannot verify => cannot proceed; blocked, not silently passed.
            task.state = transition(task.state, "block")
            task.result = {"blocked": f"missing verifier {task.verifier_id}"}
            self._persist_task(task)
            return

        target = task.args.get("path") if isinstance(task.args.get("path"), str) else None
        result = self.gateway.dispatch(task.id, task.capability_id, task.args, target=target)

        task.state = transition(task.state, "verify")
        self._persist_task(task)

        verification = self._verify(task, result)
        if verification is None:
            task.state = transition(task.state, "complete_verified")
            task.result = {"action_id": result.record_id, "status": result.status.value}
        elif verification.level == VerificationLevel.MODEL_REVIEWED:
            task.state = transition(task.state, "complete_unverified")
            task.result = {"action_id": result.record_id, "model_reviewed": True}
        elif verification.passed:
            task.state = transition(task.state, "complete_verified")
            task.result = {
                "action_id": result.record_id,
                "claims": [c.text for c in verification.claims],
            }
        else:
            task.state = transition(task.state, "retry")
            self._persist_task(task)
            self._handle_retry(task)
            return
        self._persist_task(task)
        if verification is not None:
            self._persist_verification(task, verification)

    def _verify(self, task: Task, result: Any) -> VerificationResult | None:
        if not result.success:
            return VerificationResult(
                passed=False,
                evidence={"error": "dispatch failed"},
                level=VerificationLevel.DETERMINISTIC,
            )
        if not task.verifier_id:
            return None
        verifier = self.verifiers[task.verifier_id]
        output = (result.output or {}).get("output") or {}
        expected = output.get("files") if isinstance(output, dict) else None
        # Verify the workspace the capability actually acted on.
        workspace = task.args.get("path") if isinstance(task.args.get("path"), str) else None
        return verifier.verify(
            VerificationContext(
                objective_id=task.objective_id,
                task_id=task.id,
                workspace_path=str(workspace or self._workspace),
                metadata={
                    "expected_files": expected or [],
                    "report": output,
                    "max_depth": task.args.get("max_depth"),
                },
            )
        )

    def _handle_retry(self, task: Task) -> None:
        if task.attempt >= self._budgets.max_retries_per_task:
            task.state = transition(task.state, "fail")
            self._persist_task(task)
            return
        now = _now_iso()
        retry = Task(
            objective_id=task.objective_id,
            title=task.title,
            capability_id=task.capability_id,
            args=dict(task.args),
            verifier_id=task.verifier_id,
            verifier_locked=task.verifier_locked,
            depends_on=list(task.depends_on),
            attempt=task.attempt + 1,
            supersedes=task.id,
            created_at=now,
            updated_at=now,
        )
        retry.state = transition(retry.state, "accept")
        retry.state = transition(retry.state, "start_planning")
        retry.state = transition(retry.state, "plan_ready")
        task.state = transition(task.state, "fail")  # the old task is terminal
        with UnitOfWork(self.db_path) as uow, uow.transaction():
            uow.write_task(task)
            uow.write_task(retry)
            for dependent in self._tasks:
                if task.id in dependent.depends_on:
                    dependent.depends_on = [
                        retry.id if dep == task.id else dep for dep in dependent.depends_on
                    ]
                    uow.write_task(dependent)
            uow.write_events(
                [
                    self._event("TaskRetried", "task", retry.id, {"supersedes": task.id}),
                ]
            )
        self._tasks.append(retry)
        self._retries += 1

    def _persist_verification(self, task: Task, verification: VerificationResult) -> None:
        with UnitOfWork(self.db_path) as uow, uow.transaction():
            uow.write_verification(
                task_id=task.id,
                verifier_id=task.verifier_id or "none",
                passed=verification.passed,
                level=verification.level.value,
                claims=[asdict(claim) for claim in verification.claims],
                evidence=verification.evidence,
                verified_at=_now_iso(),
            )
            uow.write_events(
                [
                    self._event(
                        "VerificationReported",
                        "task",
                        task.id,
                        {
                            "task_id": task.id,
                            "verifier_id": task.verifier_id,
                            "passed": verification.passed,
                            "level": verification.level.value,
                        },
                    )
                ]
            )

    def _recover(self) -> None:
        """Restart recovery: in-flight tasks return to READY, deps remapped."""
        supersede_map: dict[str, str] = {}
        for task in self._tasks:
            if task.supersedes:
                supersede_map[task.supersedes] = task.id
        changed: list[Task] = []
        for task in self._tasks:
            remapped = [supersede_map.get(dep, dep) for dep in task.depends_on]
            if remapped != task.depends_on:
                task.depends_on = remapped
                changed.append(task)
            if task.state in (TaskState.RUNNING, TaskState.VERIFYING):
                task.checkpoint = {**(task.checkpoint or {}), "recovered_from": task.state.value}
                if task.state == TaskState.RUNNING:
                    task.state = transition(task.state, "pause")
                    task.state = transition(task.state, "resume")
                else:
                    task.state = transition(task.state, "retry")
                    task.state = transition(task.state, "resume")
                changed.append(task)
        with UnitOfWork(self.db_path) as uow, uow.transaction():
            for task in changed:
                task.updated_at = _now_iso()
                uow.write_task(task)
                uow.write_events(
                    [
                        self._event(
                            "TaskRecovered",
                            "task",
                            task.id,
                            {"new_state": task.state.value, "checkpoint": task.checkpoint},
                        )
                    ]
                )

    def _report(self, objective_id: str) -> ObjectiveReport:
        with UnitOfWork(self.db_path) as uow:
            tasks = uow.list_tasks_by_objective(objective_id)
        # A superseded task's terminal state says nothing about the objective.
        superseded = {task.supersedes for task in tasks if task.supersedes}
        active = [task for task in tasks if task.id not in superseded]
        states = [task.state for task in active]
        if any(state == TaskState.BLOCKED for state in states):
            outcome = OUTCOME_BLOCKED
        elif any(state == TaskState.COMPLETED for state in states) and any(
            state.is_terminal and state != TaskState.COMPLETED for state in states
        ):
            outcome = OUTCOME_PARTIAL
        elif states and all(state == TaskState.COMPLETED for state in states):
            outcome = OUTCOME_VERIFIED
        elif states and all(state in _COMPLETED_STATES for state in states):
            outcome = OUTCOME_UNVERIFIED
        elif any(state in _COMPLETED_STATES for state in states):
            outcome = OUTCOME_PARTIAL
        else:
            outcome = OUTCOME_FAILED
        return ObjectiveReport(
            objective_id=objective_id,
            outcome=outcome,
            task_states={task.id: task.state.value for task in tasks},
            steps_run=self._steps_run,
            retries=self._retries,
            elapsed_s=round(time.monotonic() - self._started, 2),
            budget_exceeded=self._budget_exceeded,
        )

    def _emit_finish(self, objective_id: str, outcome: str, reason: str) -> None:
        with UnitOfWork(self.db_path) as uow, uow.transaction():
            uow.write_events(
                [
                    self._event(
                        "ObjectiveFinished",
                        "objective",
                        objective_id,
                        {"outcome": outcome, "reason": reason},
                    )
                ]
            )

    @staticmethod
    def _event(
        event_type: str, aggregate_type: str, aggregate_id: str, payload: dict[str, Any]
    ) -> DomainEvent:
        return DomainEvent(
            aggregate_type=aggregate_type,
            aggregate_id=aggregate_id,
            event_type=event_type,
            payload=payload,
            source=SourceLabel.HOST,
            created_at=_now_iso(),
            user_visible=True,
        )
