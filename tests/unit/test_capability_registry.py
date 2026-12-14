"""Capability registry: RULE-A gate at registration, lookup, specs."""

from __future__ import annotations

from dataclasses import dataclass, field

import pytest

from orion.capabilities.base import Capability, CapabilityResult, empty_schema
from orion.capabilities.registry import CapabilityRegistry, default_registry
from orion.capabilities.workspace_inspect import WorkspaceInspect
from orion.domain.models import CapabilitySpec
from orion.shared.enums import Effect, UndoPolicy
from orion.shared.phase_features import get_current_phase, set_current_phase

pytestmark = pytest.mark.unit


@dataclass
class _FakeCapability(Capability):
    spec: CapabilitySpec = field(
        default_factory=lambda: CapabilitySpec(
            id="fake.mutate",
            version="1.0.0",
            description="mutating fake",
            input_schema=empty_schema(),
            output_schema=empty_schema(),
            effects=Effect.NONE,
            undo=UndoPolicy.NONE,
        )
    )

    def __call__(self, args: dict) -> CapabilityResult:
        return CapabilityResult(success=True)


def test_register_and_lookup():
    registry = CapabilityRegistry()
    inspect = WorkspaceInspect()
    registry.register(inspect)
    assert registry.get("workspace.inspect") is inspect
    assert registry.require("workspace.inspect") is inspect
    assert registry.specs()["workspace.inspect"].effects == Effect.READ_ONLY


def test_duplicate_registration_rejected():
    registry = CapabilityRegistry()
    registry.register(WorkspaceInspect())
    with pytest.raises(ValueError, match="Duplicate"):
        registry.register(WorkspaceInspect())


def test_unknown_capability():
    registry = CapabilityRegistry()
    assert registry.get("nope") is None
    with pytest.raises(KeyError, match="Unknown capability"):
        registry.require("nope")


def test_mutating_capability_blocked_by_phase_rule_a():
    previous = get_current_phase()
    set_current_phase(3)
    try:
        with pytest.raises(RuntimeError, match="not allowed in phase 3"):
            CapabilityRegistry().register(_FakeCapability())
    finally:
        set_current_phase(previous)


def test_read_only_allowed_in_any_phase():
    previous = get_current_phase()
    set_current_phase(0)
    try:
        registry = CapabilityRegistry()
        registry.register(WorkspaceInspect())
        assert len(registry.select("any")) == 1
    finally:
        set_current_phase(previous)


def test_default_registry_has_workspace_inspect():
    specs = default_registry().specs()
    assert "workspace.inspect" in specs
