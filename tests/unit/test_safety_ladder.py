"""Safety ladder: writes are refused until backup + restore drill evidence exists."""

from __future__ import annotations

from dataclasses import dataclass, field

import pytest

from orion.capabilities.base import Capability, CapabilityResult, empty_schema
from orion.capabilities.registry import CapabilityRegistry, SafetyPrerequisiteError
from orion.domain.models import CapabilitySpec
from orion.shared.enums import Effect, UndoPolicy
from orion.shared.phase_features import get_current_phase, set_current_phase
from orion.shared.safety import SafetyLevel, level_for

pytestmark = pytest.mark.unit


@dataclass
class _WriteCapability(Capability):
    spec: CapabilitySpec = field(
        default_factory=lambda: CapabilitySpec(
            id="file.write",
            version="1.0.0",
            description="write",
            input_schema=empty_schema(),
            output_schema=empty_schema(),
            effects=Effect.IDEMPOTENT,
            undo=UndoPolicy.SNAPSHOT,
        )
    )

    def __call__(self, args: dict) -> CapabilityResult:
        return CapabilityResult(success=True)


@pytest.fixture(autouse=True)
def _phase_four():
    previous = get_current_phase()
    set_current_phase(4)
    yield
    set_current_phase(previous)


def test_levels_are_declared_per_capability():
    assert level_for("workspace.inspect") == SafetyLevel.READ_ONLY_INSPECTION
    assert level_for("file.write") == SafetyLevel.FILE_GIT_WRITES
    assert level_for("shell.exec") == SafetyLevel.SHELL_BUILD_TEST
    assert level_for("unknown.capability") == SafetyLevel.READ_ONLY_INSPECTION


def test_write_refused_below_ladder():
    registry = CapabilityRegistry(SafetyLevel.STOP_SECURED_PIPE)
    with pytest.raises(SafetyPrerequisiteError, match="requires L6"):
        registry.register(_WriteCapability())
    assert registry.get("file.write") is None


def test_write_allowed_after_drill_level():
    registry = CapabilityRegistry(SafetyLevel.FILE_GIT_WRITES)
    registry.register(_WriteCapability())
    assert registry.get("file.write") is not None
