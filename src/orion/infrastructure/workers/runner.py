"""Capability worker runner — subprocess with timeout/output limits/cancellation."""

from __future__ import annotations

import json
import subprocess
import sys
import time
from dataclasses import dataclass
from typing import Any

from orion.domain.models import Limits


@dataclass(frozen=True)
class WorkerResult:
    success: bool
    exit_code: int = 0
    stdout: str = ""
    stderr: str = ""
    artifact_id: str | None = None
    duration_ms: int = 0
    error: str | None = None


class ProcessWorker:
    """Runs ONE capability entrypoint as a subprocess under limits."""

    def __init__(self, limits: Limits | None = None) -> None:
        self._limits = limits or Limits()
        self._process: subprocess.Popen[bytes] | None = None

    def run(
        self, entrypoint: str, args: dict[str, Any], cancellation_token: Any = None
    ) -> WorkerResult:
        start = time.time()
        module, _, func = entrypoint.partition(":")
        cmd = [
            sys.executable,
            "-m",
            f"orion.capabilities.{module}",
            func,
            "--args-json",
            json.dumps(args),
        ]
        max_out = self._limits.max_output_bytes
        try:
            self._process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                stdin=subprocess.DEVNULL,
                start_new_session=True,
            )
            try:
                stdout, stderr = self._process.communicate(timeout=self._limits.timeout_ms / 1000.0)
            except subprocess.TimeoutExpired:
                self._kill_tree()
                return WorkerResult(
                    success=False,
                    exit_code=-1,
                    error=f"Timeout after {self._limits.timeout_ms}ms",
                    duration_ms=int((time.time() - start) * 1000),
                )
            exit_code = self._process.returncode or 0
            stdout_s = stdout.decode("utf-8", errors="replace")
            stderr_s = stderr.decode("utf-8", errors="replace")
            if len(stdout_s) > max_out:
                stdout_s = stdout_s[:max_out] + "\n[TRUNCATED]"
            if len(stderr_s) > max_out:
                stderr_s = stderr_s[:max_out] + "\n[TRUNCATED]"
            over = len(stdout) > max_out or len(stderr) > max_out
            return WorkerResult(
                success=(exit_code == 0 and not over),
                exit_code=exit_code,
                stdout=stdout_s,
                stderr=stderr_s,
                duration_ms=int((time.time() - start) * 1000),
            )
        except Exception as exc:
            return WorkerResult(
                success=False,
                exit_code=-1,
                error=str(exc),
                duration_ms=int((time.time() - start) * 1000),
            )

    def _kill_tree(self) -> None:
        if self._process is None:
            return
        pid = self._process.pid
        try:
            if sys.platform == "win32":
                subprocess.run(
                    ["taskkill", "/T", "/F", "/PID", str(pid)],
                    capture_output=True,
                    check=False,
                    timeout=10,
                )
            else:
                import os
                import signal

                os.killpg(os.getpgid(pid), signal.SIGTERM)
        except Exception:
            pass
        finally:
            self._process = None

    def cancel(self) -> None:
        self._kill_tree()


class WorkerRunner:
    """High-level runner used by the Action Gateway."""

    def __init__(self, limits: Limits | None = None) -> None:
        self._limits = limits

    def run(
        self,
        capability_id: str,
        entrypoint: str,
        args: dict[str, Any],
        cancellation_token: Any = None,
    ) -> WorkerResult:
        return ProcessWorker(self._limits).run(entrypoint, args, cancellation_token)
