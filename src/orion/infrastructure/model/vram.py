"""VRAM probing via nvidia-smi (Phase 7).

Returns None when nvidia-smi is unavailable, so callers can proceed with
the configured context instead of pretending to know.
"""

from __future__ import annotations

import subprocess

NVIDIA_SMI_TIMEOUT_S = 10


def free_vram_mb(gpu_uuid: str | None = None) -> int | None:
    command = ["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"]
    if gpu_uuid:
        command[1:1] = ["-i", gpu_uuid]
    try:
        result = subprocess.run(
            command, capture_output=True, text=True, timeout=NVIDIA_SMI_TIMEOUT_S, check=False
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    lines = [line.strip() for line in result.stdout.splitlines() if line.strip().isdigit()]
    return int(lines[0]) if lines else None
