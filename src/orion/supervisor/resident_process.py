"""ResidentProcess — the supervisor owns the resident's Job Object.

The resident and every process it spawns (workers, shells) inherit job
membership, so terminating the job on Stop kills the whole tree even when
the resident is hung and cannot respond.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

from orion.infrastructure.workers.job_object import JobObject


class ResidentProcess:
    def __init__(self, command: list[str], job_name: str = "OrionResidentJob") -> None:
        self.command = command
        self.job = JobObject(job_name)
        self.process: subprocess.Popen[bytes] | None = None

    def start(self, cwd: Path | None = None) -> int:
        self.process = subprocess.Popen(
            self.command,
            cwd=str(cwd) if cwd else None,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL,
        )
        self.job.assign_process(self.process.pid)
        return self.process.pid

    @property
    def pid(self) -> int | None:
        return self.process.pid if self.process is not None else None

    def is_alive(self) -> bool:
        return self.process is not None and self.process.poll() is None

    def wait(self, timeout_s: float | None = None) -> int | None:
        if self.process is None:
            return None
        try:
            return self.process.wait(timeout=timeout_s)
        except subprocess.TimeoutExpired:
            return None

    def terminate(self, exit_code: int = 1) -> None:
        """Kill the whole job tree (resident + workers)."""
        self.job.terminate(exit_code)
        if self.process is not None:
            try:
                self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.process.kill()

    def close(self) -> None:
        self.job.close()
