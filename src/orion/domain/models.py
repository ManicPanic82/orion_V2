"""Pure domain models — Objective, Task, Plan, Capability, Verifier, Event, Memory, Model, Job.

All domain objects are pure Python dataclasses. Persistence mapping lives in infrastructure.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from orion.shared.enums import (
    Effect,
    SourceLabel,
    TaskState,
    UndoPolicy,
    VerificationLevel,
)
from orion.shared.ids import (
    new_memory_id,
    new_objective_id,
    new_task_id,
)

# ──────────────────────────────────────────────────────────────────────
# Objective
# ──────────────────────────────────────────────────────────────────────


@dataclass
class Objective:
    """What the user wants, with constraints, budgets and completion criteria."""

    id: str = field(default_factory=new_objective_id)
    intent_text: str = ""
    plan_ref: str | None = None  # plan_id
    constraints: dict[str, Any] = field(default_factory=dict)
    budgets: dict[str, Any] = field(
        default_factory=dict
    )  # time_s, max_steps, max_retries, token_budget
    completion_criteria: list[str] = field(default_factory=list)
    created_at: str = ""
    updated_at: str = ""


# ──────────────────────────────────────────────────────────────────────
# Task
# ──────────────────────────────────────────────────────────────────────


@dataclass
class Task:
    """One planned step of an objective, with dependencies and a verifier."""

    id: str = field(default_factory=new_task_id)
    objective_id: str = ""
    title: str = ""
    state: TaskState = TaskState.PROPOSED
    verifier_id: str | None = None  # bound at planning time, locked once running
    verifier_locked: bool = False
    depends_on: list[str] = field(default_factory=list)  # task_ids
    attempt: int = 0
    checkpoint: dict[str, Any] | None = None
    result: dict[str, Any] | None = None
    supersedes: str | None = None  # retry → old task id
    capability_id: str = ""  # the capability this step dispatches
    args: dict[str, Any] = field(default_factory=dict)
    created_at: str = ""
    updated_at: str = ""


# ──────────────────────────────────────────────────────────────────────
# Plan
# ──────────────────────────────────────────────────────────────────────


@dataclass
class PlanStep:
    """One step in a hierarchical plan."""

    title: str
    description: str = ""
    verifier_id: str | None = None
    depends_on: list[str] = field(default_factory=list)  # step indices or ids


@dataclass
class Plan:
    """Hierarchical plan with task dependencies."""

    id: str = ""
    objective_id: str = ""
    steps: list[PlanStep] = field(default_factory=list)
    verifier_binding: dict[str, str] = field(default_factory=dict)  # step → verifier_id
    created_at: str = ""
    updated_at: str = ""


# ──────────────────────────────────────────────────────────────────────
# Capability
# ──────────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Limits:
    timeout_ms: int = 30_000
    max_output_bytes: int = 1_048_576
    max_files: int = 100
    concurrency: int = 1


@dataclass(frozen=True)
class CapabilitySpec:
    """Versioned, typed capability definition."""

    id: str  # "workspace.inspect", "file.write", "shell.exec"
    version: str  # semver
    description: str
    input_schema: dict[str, Any]
    output_schema: dict[str, Any]
    effects: Effect
    undo: UndoPolicy
    limits: Limits = field(default_factory=Limits)
    requires: frozenset[str] = frozenset()
    reconcile: bool = False
    entrypoint: str = ""  # "orion.capabilities.file_tools:write"
    user_description: str = ""


def select_capabilities(
    task_kind: str, registry: dict[str, CapabilitySpec]
) -> list[CapabilitySpec]:
    """Expose only capabilities relevant to the task — ROADMAP §6.5."""
    # Phase 0 placeholder: return all registered for now; refined in Phase 3+ by task_kind
    return list(registry.values())


# ──────────────────────────────────────────────────────────────────────
# Verifier
# ──────────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Claim:
    """One factual claim — source is host or user, never model-only for deterministic."""

    source: str  # "host" | "user"
    text: str


@dataclass
class VerificationResult:
    passed: bool
    claims: tuple[Claim, ...] = ()
    evidence: dict[str, Any] = field(default_factory=dict)
    level: VerificationLevel = VerificationLevel.DETERMINISTIC


@dataclass
class VerificationContext:
    objective_id: str = ""
    task_id: str = ""
    workspace_path: str = ""
    artifacts: list[str] = field(default_factory=list)  # artifact_ids
    metadata: dict[str, Any] = field(default_factory=dict)


# ──────────────────────────────────────────────────────────────────────
# Event (append-only outbox)
# ──────────────────────────────────────────────────────────────────────


@dataclass
class DomainEvent:
    """Outbox event — committed in same transaction as state change."""

    seq: int = 0  # assigned by DB AUTOINCREMENT
    aggregate_type: str = ""  # "task", "objective", "action"
    aggregate_id: str = ""
    event_type: str = ""  # TaskStateChanged, ActionRecorded, etc.
    payload: dict[str, Any] = field(default_factory=dict)
    source: SourceLabel = SourceLabel.HOST
    correlation_id: str | None = None
    causation_id: str | None = None
    level: str = "info"  # info | notice | alert
    user_visible: bool = False
    notification_kind: str | None = None  # done | stuck | needs_you
    created_at: str = ""


# ──────────────────────────────────────────────────────────────────────
# Memory
# ──────────────────────────────────────────────────────────────────────


@dataclass
class MemoryRecord:
    """One memory record with provenance — ROADMAP §7."""

    id: str = field(default_factory=new_memory_id)
    kind: str = ""  # working | episodic | semantic | procedural | project
    content: str = ""
    source: SourceLabel = SourceLabel.USER
    confidence: float = 1.0  # 0..1
    scope: str | None = None  # project name / path
    created_at: str = ""
    last_confirmed_at: str = ""
    correction_history: list[dict[str, Any]] = field(default_factory=list)
    contradicts: list[str] = field(default_factory=list)  # ids of contradictory records


# ──────────────────────────────────────────────────────────────────────
# Model profile
# ──────────────────────────────────────────────────────────────────────


@dataclass
class ModelProfile:
    """Measured capability profile for one model digest and task kind."""

    id: str = ""  # e.g. "orion-heretic-q4km"
    digest: str = ""  # SHA-256 of GGUF or blob digest
    task_kind: str = ""  # "" = general; else "J1".."J5", "chat", ...
    provider: str = "ollama"
    num_ctx: int = 8192
    warm_tokens_per_sec: float = 0.0
    first_token_ms: float = 0.0
    peak_vram_mb: int = 0
    cold_start_s: float = 0.0
    tool_call_valid_rate: float = 0.0  # with one repair
    correct_capability_rate: float = 0.0
    measured_at: str = ""


@dataclass
class RoutingDecision:
    """Explainable model choice — ROADMAP §10.2."""

    task_kind: str = ""
    chosen_model: str = ""
    reason: str = ""  # measured capability + availability
    alternatives: list[str] = field(default_factory=list)


# ──────────────────────────────────────────────────────────────────────
# Job brief
# ──────────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Budgets:
    time_budget_s: int = 1200  # 20 min default
    max_steps: int = 12
    max_retries_per_task: int = 2
    token_budget: int | None = None  # None = unlimited until measured


@dataclass
class JobBrief:
    """Recorded and displayed before work — ROADMAP §5.4. Does not wait for reply."""

    objective_id: str = ""
    plan: list[str] = field(default_factory=list)  # plain-language steps
    expected_changes: list[str] = field(default_factory=list)
    limits: Budgets = field(default_factory=Budgets)
    created_at: str = ""


# ──────────────────────────────────────────────────────────────────────
# Action (re-exported from action.py for convenience)
# ──────────────────────────────────────────────────────────────────────
