"""Capability registry — the only place capabilities are registered.

Registration enforces RULE-A: a world-changing capability is refused unless
the current phase manifest allows it. Read-only capabilities are permitted
in every phase. The Action Gateway dispatches only specs from here.
"""

from __future__ import annotations

from orion.capabilities.base import Capability
from orion.capabilities.workspace_inspect import WorkspaceInspect
from orion.domain.models import CapabilitySpec, select_capabilities
from orion.shared.enums import Effect
from orion.shared.phase_features import assert_capability_allowed


class CapabilityRegistry:
    def __init__(self) -> None:
        self._capabilities: dict[str, Capability] = {}

    def register(self, capability: Capability) -> None:
        spec = capability.spec
        if spec.id in self._capabilities:
            raise ValueError(f"Duplicate capability id: {spec.id}")
        assert_capability_allowed(spec.id, read_only=spec.effects == Effect.READ_ONLY)
        self._capabilities[spec.id] = capability

    def get(self, capability_id: str) -> Capability | None:
        return self._capabilities.get(capability_id)

    def require(self, capability_id: str) -> Capability:
        capability = self.get(capability_id)
        if capability is None:
            raise KeyError(f"Unknown capability: {capability_id}")
        return capability

    def specs(self) -> dict[str, CapabilitySpec]:
        return {cid: cap.spec for cid, cap in self._capabilities.items()}

    def list_capabilities(self) -> list[CapabilitySpec]:
        return [cap.spec for cap in self._capabilities.values()]

    def select(self, task_kind: str) -> list[CapabilitySpec]:
        return select_capabilities(task_kind, self.specs())


def default_registry() -> CapabilityRegistry:
    registry = CapabilityRegistry()
    registry.register(WorkspaceInspect())
    return registry
