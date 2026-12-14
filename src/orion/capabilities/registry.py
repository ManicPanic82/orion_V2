"""Capability registry — the only place capabilities are registered.

Registration enforces RULE-A: a world-changing capability is refused unless
the current phase manifest allows it. Read-only capabilities are permitted
in every phase. The Action Gateway dispatches only specs from here.
"""

from __future__ import annotations

from orion.capabilities.base import Capability
from orion.capabilities.file_tools import FileDelete, FileRead, FileWrite
from orion.capabilities.git_tools import GitDiff, GitSnapshot
from orion.capabilities.shell_tools import ShellExec
from orion.capabilities.test_tools import TestRun
from orion.capabilities.workspace_inspect import WorkspaceInspect
from orion.domain.models import CapabilitySpec, select_capabilities
from orion.shared.enums import Effect
from orion.shared.phase_features import assert_capability_allowed
from orion.shared.safety import SafetyLevel, level_for


class SafetyPrerequisiteError(RuntimeError):
    """A capability's safety-ladder prerequisite has not been met."""


class CapabilityRegistry:
    def __init__(self, satisfied_level: SafetyLevel = SafetyLevel.STOP_SECURED_PIPE) -> None:
        self.satisfied_level = satisfied_level
        self._capabilities: dict[str, Capability] = {}
        self.refused: dict[str, str] = {}

    def register_if_allowed(self, capability: Capability) -> bool:
        """Register when the ladder and phase allow it; otherwise record why not."""
        try:
            self.register(capability)
        except (SafetyPrerequisiteError, RuntimeError) as exc:
            self.refused[capability.spec.id] = str(exc)
            return False
        return True

    def register(self, capability: Capability) -> None:
        spec = capability.spec
        if spec.id in self._capabilities:
            raise ValueError(f"Duplicate capability id: {spec.id}")
        required = level_for(spec.id)
        if required > self.satisfied_level:
            raise SafetyPrerequisiteError(
                f"Safety prerequisite not met for {spec.id}: requires L{int(required)}, "
                f"satisfied L{int(self.satisfied_level)} (backup + restore drill first)"
            )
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


def default_registry(
    satisfied_level: SafetyLevel = SafetyLevel.STOP_SECURED_PIPE,
) -> CapabilityRegistry:
    registry = CapabilityRegistry(satisfied_level)
    registry.register(WorkspaceInspect())
    registry.register(FileRead())
    # Writes register only when the safety ladder allows them (backup + drill).
    # Shell/build-test needs L7, which this build does not satisfy yet.
    for capability in (FileWrite(), FileDelete(), GitSnapshot(), GitDiff(), ShellExec(), TestRun()):
        registry.register_if_allowed(capability)
    return registry
