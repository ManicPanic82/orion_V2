"""Capability base — typed tools (ROADMAP §8).

Each capability declares id, version, schemas, effects, undo policy, limits,
reconcile behaviour. The Action Gateway is the single dispatch point.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from orion.domain.models import CapabilitySpec


@dataclass(frozen=True)
class CapabilityResult:
    success: bool
    exit_code: int = 0
    output: dict[str, Any] = field(default_factory=dict)
    error: str | None = None


class Capability:
    """Base for typed capability implementations."""

    spec: CapabilitySpec

    def __call__(self, args: dict[str, Any]) -> CapabilityResult:
        raise NotImplementedError


def empty_schema() -> dict[str, Any]:
    return {"type": "object", "properties": {}, "additionalProperties": False}
