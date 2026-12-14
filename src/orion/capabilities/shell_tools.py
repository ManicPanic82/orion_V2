"""General shell execution (Phase 5).

The command runs as a child process tree inside the worker's Job Object, so
timeout, cancellation or worker death kills the whole tree (no orphans).
Output is bounded by the capability limits; the gateway persists the intent
first and there is no approval step.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from orion.capabilities.base import Capability, CapabilityResult
from orion.domain.models import CapabilitySpec, Limits
from orion.infrastructure.workers.shell import run_captured
from orion.shared.enums import Effect, UndoPolicy


@dataclass
class ShellExec(Capability):
    spec: CapabilitySpec = field(
        default_factory=lambda: CapabilitySpec(
            id="shell.exec",
            version="1.0.0",
            description="Run a shell command in a working directory.",
            input_schema={
                "type": "object",
                "properties": {
                    "command": {"type": "string"},
                    "cwd": {"type": "string"},
                    "timeout_ms": {"type": "integer", "minimum": 1000},
                },
                "required": ["command"],
                "additionalProperties": False,
            },
            output_schema={
                "type": "object",
                "properties": {
                    "stdout": {"type": "string"},
                    "stderr": {"type": "string"},
                    "exit_code": {"type": "integer"},
                    "timed_out": {"type": "boolean"},
                    "truncated": {"type": "boolean"},
                },
            },
            effects=Effect.NONE,
            undo=UndoPolicy.NONE,
            limits=Limits(timeout_ms=120_000, max_output_bytes=1_048_576),
            reconcile=False,
            entrypoint="shell_tools:exec",
            user_description="Run a command.",
        )
    )

    def __call__(self, args: dict[str, Any]) -> CapabilityResult:
        command = str(args["command"])
        cwd = Path(args.get("cwd") or ".").resolve()
        if not cwd.is_dir():
            return CapabilityResult(success=False, error=f"Working directory not found: {cwd}")
        requested_ms = int(args.get("timeout_ms") or self.spec.limits.timeout_ms)
        timeout_s = min(requested_ms, self.spec.limits.timeout_ms) / 1000.0
        run = run_captured(
            command,
            cwd=cwd,
            timeout_s=timeout_s,
            max_stdout=self.spec.limits.max_output_bytes,
            max_stderr=self.spec.limits.max_output_bytes,
        )
        stdout, stderr = run["stdout"], run["stderr"]
        success = run["exit_code"] == 0 and not run["timed_out"]
        return CapabilityResult(
            success=success,
            exit_code=run["exit_code"],
            output={
                "stdout": stdout,
                "stderr": stderr,
                "exit_code": run["exit_code"],
                "timed_out": run["timed_out"],
                "truncated": run["truncated"],
            },
            error="Command timed out; process tree terminated" if run["timed_out"] else None,
        )


def execute(args: dict[str, Any]) -> CapabilityResult:
    return ShellExec()(args)
