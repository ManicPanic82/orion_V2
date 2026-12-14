"""ObjectiveRunner — Phase 3 vertical slice.

One objective → one plan step → one capability dispatched through the Action
Gateway → one deterministic host verifier → final task state, with every
transition persisted and reported as a durable event.

The capability's report is treated as untrusted: the verifier recomputes the
workspace from disk and compares. The full planning/retry engine is Phase 4;
this proves the vertical path end to end.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from orion.application.gateway.action_gateway import ActionGateway
from orion.application.use_cases.interpret_intent import build_intent
from orion.domain.models import (
    DomainEvent,
    JobBrief,
    Objective,
    Plan,
    PlanStep,
    Task,
    VerificationContext,
)
from orion.domain.task_machine import transition
from orion.infrastructure.persistence.sqlite.uow import UnitOfWork
from orion.shared.enums import SourceLabel
from orion.verifiers.base import Verifier


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


@dataclass
class ObjectiveOutcome:
    objective_id: str
    plan_id: str
    task_id: str
    action_id: str | None = None
    passed: bool = False
    claims: list[str] = field(default_factory=list)
    evidence: dict[str, Any] = field(default_factory=dict)
    final_state: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class ObjectiveRunner:
    def __init__(
        self,
        db_path: Path,
        gateway: ActionGateway,
        verifiers: dict[str, Verifier],
        capability_id: str = "workspace.inspect",
        verifier_id: str = "file_list_counts",
    ) -> None:
        self.db_path = db_path
        self.gateway = gateway
        self.verifiers = verifiers
        self.capability_id = capability_id
        self.verifier_id = verifier_id

    def run(self, intent_text: str, workspace_path: str) -> ObjectiveOutcome:
        intent = build_intent(intent_text)
        if not intent.text:
            raise ValueError("Empty intent")
        workspace = Path(workspace_path).resolve()
        if not workspace.exists():
            raise ValueError(f"Workspace not found: {workspace}")

        now = _now_iso()
        objective = Objective(intent_text=intent.text, created_at=now, updated_at=now)
        task = Task(
            objective_id=objective.id,
            title=f"Inspect {workspace.name}",
            verifier_id=self.verifier_id,
            created_at=now,
            updated_at=now,
        )
        plan = Plan(
            id=f"plan_{objective.id}",
            objective_id=objective.id,
            steps=[PlanStep(title=task.title, verifier_id=self.verifier_id)],
            verifier_binding={"0": self.verifier_id},
            created_at=now,
            updated_at=now,
        )
        objective.plan_ref = plan.id

        # Planning transitions are persisted with the brief before any work.
        for trigger in ("accept", "start_planning", "plan_ready"):
            task.state = transition(task.state, trigger)
        self._persist_planning(objective, plan, task, workspace)

        # Run the single step through the gateway.
        task.state = transition(task.state, "start")
        self._persist_task(task, "TaskStateChanged", {"task_id": task.id})

        # max_depth must cover the tree the host verifier walks independently;
        # Phase 4's engine will derive both from the same task parameters.
        dispatch = self.gateway.dispatch(
            task.id,
            self.capability_id,
            {"path": str(workspace), "max_depth": 32},
            target=str(workspace),
        )
        outcome = ObjectiveOutcome(
            objective_id=objective.id,
            plan_id=plan.id,
            task_id=task.id,
            action_id=dispatch.record_id,
        )

        if not dispatch.success:
            task.state = transition(task.state, "fail")
            self._persist_task(
                task,
                "TaskStateChanged",
                {"task_id": task.id, "reason": "capability dispatch failed"},
            )
            outcome.final_state = task.state.value
            return outcome

        # Verify the untrusted report against the real workspace.
        task.state = transition(task.state, "verify")
        self._persist_task(task, "TaskStateChanged", {"task_id": task.id})
        reported = (dispatch.output or {}).get("output") or {}
        reported_files = [str(f) for f in reported.get("files", [])]
        verifier = self.verifiers[task.verifier_id or self.verifier_id]
        verification = verifier.verify(
            VerificationContext(
                objective_id=objective.id,
                task_id=task.id,
                workspace_path=str(workspace),
                metadata={"expected_files": reported_files},
            )
        )
        if verification.passed:
            task.state = transition(task.state, "complete_verified")
        elif verification.level.value == "model_reviewed":
            task.state = transition(task.state, "complete_unverified")
        else:
            task.state = transition(task.state, "fail")

        outcome.passed = verification.passed
        outcome.claims = [claim.text for claim in verification.claims]
        outcome.evidence = verification.evidence
        outcome.final_state = task.state.value
        self._persist_verification(task, verifier.id, verification)
        return outcome

    # ── persistence helpers (one transaction each) ────────────────────
    def _persist_planning(
        self, objective: Objective, plan: Plan, task: Task, workspace: Path
    ) -> None:
        brief = JobBrief(
            objective_id=objective.id,
            plan=[step.title for step in plan.steps],
            expected_changes=[],
            created_at=_now_iso(),
        )
        with UnitOfWork(self.db_path) as uow, uow.transaction():
            uow.write_objective(objective)
            uow.write_plan(plan)
            uow.write_task(task)
            uow.write_events(
                [
                    self._event(
                        "ObjectiveCreated", objective.id, {"intent": objective.intent_text}
                    ),
                    self._event("PlanCreated", plan.id, {"steps": brief.plan}),
                    self._event(
                        "JobBriefPosted",
                        objective.id,
                        {
                            "objective_id": objective.id,
                            "plan": brief.plan,
                            "expected_changes": brief.expected_changes,
                            "limits": {"workspace": str(workspace)},
                        },
                    ),
                    self._event(
                        "TaskStateChanged",
                        task.id,
                        {"task_id": task.id, "new_state": task.state.value},
                    ),
                ]
            )

    def _persist_task(self, task: Task, event_type: str, payload: dict[str, Any]) -> None:
        task.updated_at = _now_iso()
        payload = {**payload, "new_state": task.state.value}
        with UnitOfWork(self.db_path) as uow, uow.transaction():
            uow.write_task(task)
            uow.write_events([self._event(event_type, task.id, payload)])

    def _persist_verification(self, task: Task, verifier_id: str, verification: Any) -> None:
        task.updated_at = _now_iso()
        with UnitOfWork(self.db_path) as uow, uow.transaction():
            uow.write_task(task)
            uow.write_verification(
                task_id=task.id,
                verifier_id=verifier_id,
                passed=verification.passed,
                level=verification.level.value,
                claims=[asdict(claim) for claim in verification.claims],
                evidence=verification.evidence,
                verified_at=_now_iso(),
            )
            uow.write_events(
                [
                    self._event(
                        "TaskStateChanged",
                        task.id,
                        {"task_id": task.id, "new_state": task.state.value},
                    ),
                    self._event(
                        "VerificationReported",
                        task.id,
                        {
                            "task_id": task.id,
                            "verifier_id": verifier_id,
                            "passed": verification.passed,
                            "level": verification.level.value,
                        },
                    ),
                ]
            )

    @staticmethod
    def _event(event_type: str, aggregate_id: str, payload: dict[str, Any]) -> DomainEvent:
        return DomainEvent(
            aggregate_type="objective"
            if event_type.startswith(("Objective", "Plan", "JobBrief"))
            else "task",
            aggregate_id=aggregate_id,
            event_type=event_type,
            payload=payload,
            source=SourceLabel.HOST,
            created_at=_now_iso(),
            user_visible=True,
        )
