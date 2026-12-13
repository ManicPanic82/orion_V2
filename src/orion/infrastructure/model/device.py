"""Device pin verification (Phase 0 pin, Phase 2 runtime check).

Inference must run on the pinned GTX 1660 by UUID, never the display-only GTX
980 and never CPU. The model server's CUDA visibility lives in its own
process environment, so this checks what is observable: the loaded model's
GPU residency from Ollama, the compute processes' GPU UUIDs from nvidia-smi,
and (when present) the CUDA_VISIBLE_DEVICES of the current process.
"""

from __future__ import annotations

import subprocess
from dataclasses import dataclass

from orion.application.ports.model import ModelProvider

NVIDIA_SMI_TIMEOUT_S = 10


@dataclass(frozen=True)
class DeviceStatus:
    pinned: bool
    expected_uuid: str | None
    loaded_device: str  # gpu | partial | cpu | not_loaded | unreachable
    compute_gpu_uuids: list[str]
    env_uuid: str | None
    reason: str


def nvidia_compute_gpu_uuids() -> list[str] | None:
    """GPU UUIDs with compute processes, or None when nvidia-smi is unavailable."""
    try:
        result = subprocess.run(
            ["nvidia-smi", "--query-compute-apps=gpu_uuid", "--format=csv,noheader"],
            capture_output=True,
            text=True,
            timeout=NVIDIA_SMI_TIMEOUT_S,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    return sorted({line.strip() for line in result.stdout.splitlines() if line.strip()})


def verify_device(provider: ModelProvider, expected_uuid: str | None = None) -> DeviceStatus:
    import os

    env_uuid = os.environ.get("CUDA_VISIBLE_DEVICES") or None
    health = provider.health()
    if not health.healthy:
        return DeviceStatus(
            pinned=False,
            expected_uuid=expected_uuid,
            loaded_device="unreachable",
            compute_gpu_uuids=[],
            env_uuid=env_uuid,
            reason=health.error or "model provider unreachable",
        )
    compute = nvidia_compute_gpu_uuids()
    device = health.device or ("not_loaded" if not health.model_loaded else "unknown")
    reasons: list[str] = []
    if device != "gpu":
        reasons.append(f"model device is {device!r} (expected 'gpu')")
    if expected_uuid is not None:
        if env_uuid is not None and env_uuid != expected_uuid:
            reasons.append(f"CUDA_VISIBLE_DEVICES {env_uuid!r} != pinned {expected_uuid!r}")
        if compute is not None and compute and set(compute) != {expected_uuid}:
            reasons.append(f"compute processes on {compute}, expected only {expected_uuid}")
    return DeviceStatus(
        pinned=not reasons,
        expected_uuid=expected_uuid,
        loaded_device=device,
        compute_gpu_uuids=compute or [],
        env_uuid=env_uuid,
        reason="; ".join(reasons) if reasons else "ok",
    )
