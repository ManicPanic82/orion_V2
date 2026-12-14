"""UnitOfWork — state changes + events in ONE transaction."""

from __future__ import annotations

import json
import sqlite3 as sqlite3_mod
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from dataclasses import asdict
from pathlib import Path
from types import TracebackType
from typing import Any

from orion.domain.action import ActionRecord
from orion.domain.models import DomainEvent, Objective, Plan, Task
from orion.infrastructure.persistence.sqlite.connection import (
    connect_wal,
    integrity_check,
)


class UnitOfWork:
    """Single writer for the DB. State + events committed atomically."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self._conn: sqlite3_mod.Connection | None = None

    def __enter__(self) -> UnitOfWork:
        self._conn = connect_wal(self.db_path)
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        if self._conn:
            self._conn.close()
            self._conn = None

    @contextmanager
    def transaction(self) -> Iterator[UnitOfWork]:
        """Explicit BEGIN IMMEDIATE … COMMIT context over this UoW's connection."""
        conn = self._require_conn()
        conn.execute("BEGIN IMMEDIATE")
        try:
            yield self
            conn.execute("COMMIT")
        except Exception:
            with suppress(sqlite3_mod.Error):
                conn.execute("ROLLBACK")
            raise

    def _require_conn(self) -> sqlite3_mod.Connection:
        if self._conn is None:
            raise RuntimeError("UnitOfWork used outside its context manager")
        return self._conn

    def write_events(self, events: list[DomainEvent]) -> list[int]:
        """Insert events, return their seq numbers."""
        conn = self._require_conn()
        return [insert_event(conn, ev) for ev in events]

    def write_task(self, task: Task) -> None:
        conn = self._require_conn()
        conn.execute(
            """
            INSERT OR REPLACE INTO tasks
            (id, aggregate_type, aggregate_id, state, verifier_id, verifier_locked,
             depends_on, attempt, checkpoint, result, supersedes,
             created_at, updated_at, capability_id, args, title)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                task.id,
                "task",
                task.objective_id,
                task.state.value,
                task.verifier_id,
                int(task.verifier_locked),
                _json(task.depends_on),
                task.attempt,
                _json(task.checkpoint),
                _json(task.result),
                task.supersedes,
                task.created_at,
                task.updated_at,
                task.capability_id,
                _json(task.args),
                task.title,
            ),
        )

    _TASK_COLUMNS = """
        id, aggregate_type, aggregate_id, state, verifier_id, verifier_locked,
        depends_on, attempt, checkpoint, result, supersedes,
        created_at, updated_at, capability_id, args, title
    """

    def read_task(self, task_id: str) -> Task | None:
        row = (
            self._require_conn()
            .execute(f"SELECT {self._TASK_COLUMNS} FROM tasks WHERE id = ?", (task_id,))
            .fetchone()
        )
        return _row_to_task(row) if row else None

    def list_tasks_by_objective(self, objective_id: str) -> list[Task]:
        rows = (
            self._require_conn()
            .execute(
                f"SELECT {self._TASK_COLUMNS} FROM tasks WHERE aggregate_id = ? ORDER BY rowid",
                (objective_id,),
            )
            .fetchall()
        )
        return [_row_to_task(row) for row in rows]

    def write_objective(self, objective: Objective) -> None:
        conn = self._require_conn()
        conn.execute(
            """
            INSERT OR REPLACE INTO objectives
            (id, intent_text, plan_ref, constraints, budgets, completion_criteria,
             created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                objective.id,
                objective.intent_text,
                objective.plan_ref,
                _json(objective.constraints),
                _json(objective.budgets),
                _json(objective.completion_criteria),
                objective.created_at,
                objective.updated_at,
            ),
        )

    def read_objective(self, objective_id: str) -> Objective | None:
        row = (
            self._require_conn()
            .execute(
                """
            SELECT id, intent_text, plan_ref, constraints, budgets,
                   completion_criteria, created_at, updated_at
            FROM objectives WHERE id = ?
            """,
                (objective_id,),
            )
            .fetchone()
        )
        if row is None:
            return None
        return Objective(
            id=row[0],
            intent_text=row[1],
            plan_ref=row[2],
            constraints=json.loads(row[3]) if row[3] else {},
            budgets=json.loads(row[4]) if row[4] else {},
            completion_criteria=json.loads(row[5]) if row[5] else [],
            created_at=row[6],
            updated_at=row[7],
        )

    def write_plan(self, plan: Plan) -> None:
        conn = self._require_conn()
        conn.execute(
            """
            INSERT OR REPLACE INTO plans
            (id, objective_id, steps, verifier_binding, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                plan.id,
                plan.objective_id,
                _json([asdict(s) for s in plan.steps]),
                _json(plan.verifier_binding),
                plan.created_at,
                plan.updated_at,
            ),
        )

    def write_action(self, action: ActionRecord) -> None:
        conn = self._require_conn()
        intent = action.intent
        evidence = action.evidence
        conn.execute(
            """
            INSERT OR REPLACE INTO action_records
            (id, task_id, capability_id, capability_version, args_hash, args_redacted,
             target, precondition, limits, status, exit_code, hashes, counts,
             artifact_id, postcondition, snapshot_id, reconcile_method, reconciled_from,
             created_at, updated_at, job_id)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                action.id,
                action.task_id,
                intent.capability_id if intent else None,
                intent.capability_version if intent else None,
                intent.args_hash if intent else None,
                _json(intent.args_redacted) if intent else None,
                intent.target if intent else None,
                _json(intent.precondition) if intent else None,
                _json(intent.limits) if intent else None,
                action.status.value,
                evidence.exit_code if evidence else None,
                _json(evidence.hashes) if evidence else None,
                _json(evidence.counts) if evidence else None,
                evidence.artifact_id if evidence else None,
                _json(evidence.postcondition) if evidence else None,
                action.snapshot_id,
                action.reconcile_method,
                action.reconciled_from,
                action.created_at,
                action.updated_at,
                intent.job_id if intent else None,
            ),
        )

    _ACTION_COLUMNS = """
        id, task_id, capability_id, capability_version, args_hash, args_redacted,
        target, precondition, limits, status, exit_code, hashes, counts,
        artifact_id, postcondition, snapshot_id, reconcile_method, reconciled_from,
        created_at, updated_at, job_id
    """

    def read_action(self, action_id: str) -> ActionRecord | None:
        row = (
            self._require_conn()
            .execute(
                f"SELECT {self._ACTION_COLUMNS} FROM action_records WHERE id = ?",
                (action_id,),
            )
            .fetchone()
        )
        return _row_to_action(row) if row else None

    def list_actions_by_status(self, status: str) -> list[ActionRecord]:
        rows = (
            self._require_conn()
            .execute(
                f"SELECT {self._ACTION_COLUMNS} FROM action_records WHERE status = ? "
                "ORDER BY created_at, id",
                (status,),
            )
            .fetchall()
        )
        return [_row_to_action(row) for row in rows]

    def write_verification(
        self,
        *,
        task_id: str,
        verifier_id: str,
        passed: bool,
        level: str,
        claims: list[dict[str, str]],
        evidence: dict[str, Any],
        verified_at: str,
        id: str | None = None,
    ) -> str:
        from orion.shared.ids import new_id

        verification_id = id or new_id("ver_")
        conn = self._require_conn()
        conn.execute(
            """
            INSERT INTO verification_results
            (id, task_id, verifier_id, passed, level, claims, evidence, verified_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                verification_id,
                task_id,
                verifier_id,
                int(passed),
                level,
                _json(claims),
                _json(evidence),
                verified_at,
            ),
        )
        return verification_id

    def write_snapshot(
        self,
        aggregate_id: str,
        snapshot_type: str,
        payload: dict[str, object],
        created_at: str,
        expires_at: str | None = None,
        id: str | None = None,
    ) -> str:
        conn = self._require_conn()
        from orion.shared.ids import new_snapshot_id

        snap_id = id or new_snapshot_id()
        conn.execute(
            """
            INSERT INTO snapshots (id, aggregate_id, snapshot_type, payload, created_at, expires_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (snap_id, aggregate_id, snapshot_type, _json(payload), created_at, expires_at),
        )
        return snap_id

    def integrity_check(self) -> str:
        return integrity_check(self._require_conn())


def insert_event(conn: sqlite3_mod.Connection, ev: DomainEvent) -> int:
    """Insert one outbox event on an open connection; return its seq.

    Shared by UnitOfWork and by stores that must commit a state change and
    its event in the same transaction (e.g. the scheduler queue).
    """
    cur = conn.execute(
        """
        INSERT INTO events
        (aggregate_type, aggregate_id, event_type, payload, source,
         correlation_id, causation_id, level, user_visible,
         notification_kind, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            ev.aggregate_type,
            ev.aggregate_id,
            ev.event_type,
            _json(ev.payload),
            ev.source.value,
            ev.correlation_id,
            ev.causation_id,
            ev.level,
            int(ev.user_visible),
            ev.notification_kind,
            ev.created_at,
        ),
    )
    if cur.lastrowid is None:  # pragma: no cover - sqlite always sets it
        raise RuntimeError("INSERT INTO events returned no rowid")
    return int(cur.lastrowid)


def _json(obj: object) -> str:
    return json.dumps(obj, separators=(",", ":"), sort_keys=True)


def _row_to_task(row: tuple[Any, ...]) -> Task:
    from orion.shared.enums import TaskState

    return Task(
        id=row[0],
        objective_id=row[2],
        title=row[15] or "",
        state=TaskState(row[3]),
        verifier_id=row[4],
        verifier_locked=bool(row[5]),
        depends_on=json.loads(row[6]) if row[6] else [],
        attempt=int(row[7]),
        checkpoint=json.loads(row[8]) if row[8] else None,
        result=json.loads(row[9]) if row[9] else None,
        supersedes=row[10],
        created_at=row[11],
        updated_at=row[12],
        capability_id=row[13] or "",
        args=json.loads(row[14]) if row[14] else {},
    )


def _row_to_action(row: tuple[Any, ...]) -> ActionRecord:
    """Inverse of UnitOfWork.write_action (column order = _ACTION_COLUMNS)."""
    from orion.domain.action import ActionIntent, Evidence
    from orion.shared.enums import ActionStatus

    intent = ActionIntent(
        capability_id=row[2],
        capability_version=row[3],
        args_hash=row[4],
        args_redacted=json.loads(row[5]) if row[5] else {},
        target=row[6],
        precondition=json.loads(row[7]) if row[7] else None,
        limits=json.loads(row[8]) if row[8] else {},
        job_id=row[20],
    )
    evidence = None
    if any(row[i] is not None for i in (10, 11, 12, 13, 14)):
        evidence = Evidence(
            exit_code=row[10],
            hashes=json.loads(row[11]) if row[11] else {},
            counts=json.loads(row[12]) if row[12] else {},
            artifact_id=row[13],
            postcondition=json.loads(row[14]) if row[14] else None,
        )
    return ActionRecord(
        id=row[0],
        task_id=row[1],
        intent=intent,
        status=ActionStatus(row[9]),
        evidence=evidence,
        snapshot_id=row[15],
        reconcile_method=row[16],
        reconciled_from=row[17],
        created_at=row[18],
        updated_at=row[19],
    )
