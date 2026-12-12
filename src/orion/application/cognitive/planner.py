"""Planner — turns an objective into tasks with bound verifiers.

Reliability for 4B models (ROADMAP §6.3): narrow typed schemas, small context
packets, JSON-schema output (validated), one repair pass, deterministic
host-side transitions. Never trusts hidden chain-of-thought.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from orion.domain.models import Plan, PlanStep

PLAN_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "steps": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "verifier_id": {"type": "string"},
                    "depends_on": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["title"],
            },
        }
    },
    "required": ["steps"],
}


@dataclass(frozen=True)
class PlanProposal:
    steps: tuple[PlanStep, ...] = ()


def parse_plan(raw: dict[str, Any], objective_id: str) -> Plan:
    steps: list[PlanStep] = []
    for s in raw.get("steps", []):
        steps.append(
            PlanStep(
                title=str(s.get("title", "")),
                description=str(s.get("description", "")),
                verifier_id=s.get("verifier_id"),
                depends_on=list(s.get("depends_on", [])),
            )
        )
    binding = {str(i): s.verifier_id for i, s in enumerate(steps) if s.verifier_id}
    return Plan(
        id=f"plan_{objective_id}", objective_id=objective_id, steps=steps, verifier_binding=binding
    )
