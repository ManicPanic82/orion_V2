"""Capability worker runner — subprocess under a Job Object.

Each worker runs the generic entrypoint in a fresh process assigned to
its own Job Object: timeout or cancellation terminates the whole process
tree (shells, test runners, grandchildren), and closing the job kills
anything left. Output is bounded, results are parsed from the worker's
JSON line, and non-zero exits/timeouts/cancellations produce a crash
report instead of a silent success.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
import uuid
from dataclasses import dataclass
from typing import Any

from orion.domain.models import Limits
from orion.infrastructure.workers.job_object import JobObject

_CREATE_NO_WINDOW = 0x08000000


@dataclass(frozen=True)
class WorkerResult:
    success: bool
    exit_code: int = 0
    stdout: str = ""
    stderr: str = ""
    artifact_id: str | None = None
    duration_ms: int = 0
    error: str | None = None
    parsed: dict[str, Any] | None = None
    timed_out: bool = False
    cancelled: bool = False
    crash: str | None = None


class ProcessWorker:
    """Runs ONE capability entrypoint as a subprocess under limits."""

    def __init__(
        self,
        limits: Limits | None = None,
        *,
        memory_limit_mb: int | None = None,
        module_root: str = "orion.capabilities",
    ) -> None:
        self._limits = limits or Limits()
        self._memory_limit_mb = memory_limit_mb
        self._module_root = module_root
        self._process: subprocess.Popen[bytes] | None = None
        self._job: JobObject | None = None
        self._cancelled = threading.Event()
        self._lock = threading.Lock()

    def run(
        self, entrypoint: str, args: dict[str, Any], cancellation_token: Any = None
    ) -> WorkerResult:
        start = time.monotonic()
        module, _, func = entrypoint.partition(":")
        cmd = [
            sys.executable,
            "-m",
            "orion.infrastructure.workers.entry",
            f"{self._module_root}.{module}:{func}",
            "--args-json",
            json.dumps(args),
        ]
        max_out = self._limits.max_output_bytes
        job: JobObject | None = None
        try:
            if sys.platform == "win32":
                job = JobObject(
                    f"OrionWorker-{os.getpid()}-{uuid.uuid4().hex[:8]}",
                    memory_limit_mb=self._memory_limit_mb,
                )
            with self._lock:
                self._job = job
                self._process = subprocess.Popen(
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    stdin=subprocess.DEVNULL,
                    creationflags=_CREATE_NO_WINDOW if sys.platform == "win32" else 0,
                    start_new_session=sys.platform != "win32",
                )
                process = self._process
            if job is not None:
                job.assign_process(process.pid)

            timed_out = False
            try:
                stdout_b, stderr_b = process.communicate(timeout=self._limits.timeout_ms / 1000.0)
            except subprocess.TimeoutExpired:
                timed_out = True
                self._terminate(job)
                stdout_b, stderr_b = process.communicate()

            cancelled = self._cancelled.is_set()
            exit_code = process.returncode or 0
            stdout_s = stdout_b.decode("utf-8", errors="replace")
            stderr_s = stderr_b.decode("utf-8", errors="replace")
            over = len(stdout_s) > max_out or len(stderr_s) > max_out
            if len(stdout_s) > max_out:
                stdout_s = stdout_s[:max_out] + "\n[TRUNCATED]"
            if len(stderr_s) > max_out:
                stderr_s = stderr_s[:max_out] + "\n[TRUNCATED]"
            parsed = _parse_worker_json(stdout_s)
            crash = _crash_report(
                timed_out=timed_out,
                cancelled=cancelled,
                exit_code=exit_code,
                timeout_ms=self._limits.timeout_ms,
                stderr=stderr_s,
            )
            return WorkerResult(
                success=(exit_code == 0 and not over and crash is None),
                exit_code=exit_code,
                stdout=stdout_s,
                stderr=stderr_s,
                duration_ms=int((time.monotonic() - start) * 1000),
                parsed=parsed,
                timed_out=timed_out,
                cancelled=cancelled,
                crash=crash,
            )
        except Exception as exc:
            return WorkerResult(
                success=False,
                exit_code=-1,
                error=str(exc),
                duration_ms=int((time.monotonic() - start) * 1000),
            )
        finally:
            with self._lock:
                self._process = None
                self._job = None
            if job is not None:
                job.close()  # kill-on-close: nothing outlives the run

    def _terminate(self, job: JobObject | None) -> None:
        if job is not None:
            job.terminate()
            return
        with self._lock:
            process = self._process
        if process is None:
            return
        if sys.platform == "win32":
            subprocess.run(
                ["taskkill", "/T", "/F", "/PID", str(process.pid)],
                capture_output=True,
                check=False,
                timeout=10,
            )
        else:
            import signal

            try:
                os.killpg(os.getpgid(process.pid), signal.SIGTERM)
            except OSError:
                process.kill()

    def cancel(self) -> None:
        """Terminate the running worker tree (thread-safe)."""
        self._cancelled.set()
        with self._lock:
            job = self._job
        self._terminate(job)


class WorkerRunner:
    """High-level runner used by the Action Gateway."""

    def __init__(self, limits: Limits | None = None, memory_limit_mb: int | None = None) -> None:
        self._limits = limits
        self._memory_limit_mb = memory_limit_mb

    def run(
        self,
        capability_id: str,
        entrypoint: str,
        args: dict[str, Any],
        cancellation_token: Any = None,
    ) -> WorkerResult:
        return ProcessWorker(self._limits, memory_limit_mb=self._memory_limit_mb).run(
            entrypoint, args, cancellation_token
        )


def _parse_worker_json(stdout: str) -> dict[str, Any] | None:
    for line in reversed(stdout.strip().splitlines()):
        line = line.strip()
        if not line:
            continue
        try:
            parsed = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(parsed, dict):
            return parsed
    return None


def _crash_report(
    *,
    timed_out: bool,
    cancelled: bool,
    exit_code: int,
    timeout_ms: int,
    stderr: str,
) -> str | None:
    if timed_out:
        return f"timeout after {timeout_ms}ms; process tree terminated"
    if cancelled:
        return "cancelled; process tree terminated"
    if exit_code != 0:
        tail = stderr.strip().splitlines()[-3:]
        return f"exit code {exit_code}: " + " | ".join(tail)
    return None
