"""Test execution with JUnit XML evidence (Phase 5, J3).

Runs a project's test command in a worker (Job-Object tree), collects the
JUnit XML when the command is pytest-compatible, and returns the parsed
counts so the J3 verifier can compare a claim with the real run.
"""

from __future__ import annotations

import sys
import tempfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from orion.capabilities.base import Capability, CapabilityResult
from orion.domain.models import CapabilitySpec, Limits
from orion.infrastructure.workers.shell import run_captured
from orion.shared.enums import Effect, UndoPolicy


def parse_junit(path: Path) -> dict[str, Any]:
    """Flatten a JUnit XML report into counts + failed case names."""
    result: dict[str, Any] = {
        "tests": 0,
        "failures": 0,
        "errors": 0,
        "skipped": 0,
        "failed_cases": [],
    }
    if not path.exists():
        return result
    root = ET.parse(path).getroot()
    suites = [root] if root.tag == "testsuite" else list(root.iter("testsuite"))
    for suite in suites:
        for key in ("tests", "failures", "errors", "skipped"):
            result[key] += int(suite.get(key) or 0)
    for case in root.iter("testcase"):
        if case.find("failure") is not None or case.find("error") is not None:
            result["failed_cases"].append(f"{case.get('classname', '')}::{case.get('name', '')}")
    return result


@dataclass
class TestRun(Capability):
    __test__ = False  # not a pytest test class despite the name

    spec: CapabilitySpec = field(
        default_factory=lambda: CapabilitySpec(
            id="test.run",
            version="1.0.0",
            description="Run a project's test suite and report results.",
            input_schema={
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "command": {"type": "string"},
                },
                "required": ["path"],
                "additionalProperties": False,
            },
            output_schema={
                "type": "object",
                "properties": {
                    "exit_code": {"type": "integer"},
                    "junit": {"type": "object"},
                    "stdout": {"type": "string"},
                    "timed_out": {"type": "boolean"},
                },
            },
            effects=Effect.NONE,
            undo=UndoPolicy.NONE,
            limits=Limits(timeout_ms=600_000, max_output_bytes=1_048_576),
            reconcile=False,
            entrypoint="test_tools:run",
            user_description="Run the project's tests.",
        )
    )

    def __call__(self, args: dict[str, Any]) -> CapabilityResult:
        cwd = Path(args["path"]).resolve()
        if not cwd.is_dir():
            return CapabilityResult(success=False, error=f"Path not found: {cwd}")
        command = str(args.get("command") or f'"{sys.executable}" -m pytest -q')
        junit_path = Path(tempfile.mkdtemp(prefix="orion-junit-")) / "junit.xml"
        if "pytest" in command:
            command = f'{command} --junitxml="{junit_path}"'

        run = run_captured(
            command,
            cwd=cwd,
            timeout_s=self.spec.limits.timeout_ms / 1000.0,
            max_stdout=self.spec.limits.max_output_bytes,
            max_stderr=self.spec.limits.max_output_bytes,
        )
        stdout, stderr = run["stdout"], run["stderr"]
        junit = parse_junit(junit_path) if junit_path.exists() else None
        success = run["exit_code"] == 0 and not run["timed_out"]
        return CapabilityResult(
            success=success,
            exit_code=run["exit_code"],
            output={
                "exit_code": run["exit_code"],
                "junit": junit,
                "stdout": stdout,
                "stderr": stderr,
                "truncated": run["truncated"],
                "timed_out": run["timed_out"],
            },
            error="Tests timed out; process tree terminated" if run["timed_out"] else None,
        )


def run(args: dict[str, Any]) -> CapabilityResult:
    return TestRun()(args)
