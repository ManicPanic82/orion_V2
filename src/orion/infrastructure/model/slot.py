"""One model resident at a time - VRAM-aware load/unload (Phase 7).

Ollama keeps models loaded between requests. The slot unloads anything that
is not the requested model (keep_alive=0), then asks the governor whether the
requested model fits; when it does not, it refuses instead of thrashing VRAM.
Only the pinned device is probed - the GTX 980 is never a target.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from orion.application.resource.manager import DegradationMode, ResourceGovernor


def _same_model(loaded: str, requested: str) -> bool:
    return loaded == requested or loaded.split(":")[0] == requested.split(":")[0]


@dataclass
class ModelSlot:
    loaded_models: Callable[[], list[str]] = lambda: []
    unload_model: Callable[[str], None] = lambda model_id: None
    governor: ResourceGovernor = field(default_factory=ResourceGovernor)

    def ensure(self, model_id: str, required_vram_mb: int, desired_ctx: int) -> dict[str, Any]:
        unloaded: list[str] = []
        for other in self.loaded_models():
            if not _same_model(other, model_id):
                self.unload_model(other)
                unloaded.append(other)
        state = self.governor.evaluate(required_vram_mb, desired_ctx)
        return {
            "model": model_id,
            "unloaded": unloaded,
            "mode": state.mode.value,
            "num_ctx": state.num_ctx,
            "free_vram_mb": state.free_vram_mb,
            "reason": state.reason,
            "load_allowed": state.mode != DegradationMode.NO_MODEL,
        }
