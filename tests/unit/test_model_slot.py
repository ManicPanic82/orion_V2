"""Model slot: one model resident, refuses when VRAM cannot fit it."""

from __future__ import annotations

import pytest

from orion.application.resource.manager import ResourceGovernor
from orion.infrastructure.model.slot import ModelSlot

pytestmark = pytest.mark.unit


def test_unloads_other_models_then_checks_vram():
    unloaded: list[str] = []
    slot = ModelSlot(
        loaded_models=lambda: ["other:latest", "primary:latest"],
        unload_model=unloaded.append,
        governor=ResourceGovernor(vram_probe=lambda: 6000),
    )
    result = slot.ensure("primary:latest", required_vram_mb=3000, desired_ctx=8192)
    assert unloaded == ["other:latest"]
    assert result["unloaded"] == ["other:latest"]
    assert result["load_allowed"] is True
    assert result["mode"] == "full"


def test_refuses_when_vram_is_insufficient():
    slot = ModelSlot(governor=ResourceGovernor(vram_probe=lambda: 900))
    result = slot.ensure("primary", required_vram_mb=3000, desired_ctx=8192)
    assert result["load_allowed"] is False
    assert result["mode"] == "no_model"


def test_same_model_is_not_unloaded():
    unloaded: list[str] = []
    slot = ModelSlot(
        loaded_models=lambda: ["primary:latest"],
        unload_model=unloaded.append,
        governor=ResourceGovernor(vram_probe=lambda: 6000),
    )
    slot.ensure("primary", required_vram_mb=1000, desired_ctx=4096)
    assert unloaded == []
