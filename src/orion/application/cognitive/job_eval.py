"""Grading for the J1-J5 coding-job eval (Phase 5).

Pure functions over a finished JobRun and the real workspace, so the
grading is testable without a model. Each returns a dict with ``passed``
and the evidence the gate record cites.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from orion.domain.models import VerificationContext


def _test_files(workspace: Path) -> dict[str, str]:
    return {
        str(path.relative_to(workspace)): path.read_text(encoding="utf-8", errors="replace")
        for path in workspace.rglob("*.py")
        if path.name.startswith("test_") or path.name.endswith("_test.py")
    }


def _run_tests(workspace: Path, command: str = "python -m pytest -q") -> dict[str, Any]:
    from orion.infrastructure.workers.shell import run_captured

    result = run_captured(command, cwd=workspace, timeout_s=300, max_stdout=20000, max_stderr=20000)
    return {
        "exit_code": result["exit_code"],
        "stdout_tail": result["stdout"][-1500:],
        "timed_out": result["timed_out"],
    }


def grade_j1(final: dict[str, Any] | None, workspace: Path) -> dict[str, Any]:
    from orion.verifiers.jobs import SymbolExistsVerifier

    if not final:
        return {"passed": False, "detail": "no final answer"}
    result = SymbolExistsVerifier().verify(
        VerificationContext(
            workspace_path=str(workspace), metadata={"citations": final.get("citations", [])}
        )
    )
    return {
        "passed": bool(result.passed and final.get("answer", "").strip()),
        "detail": result.claims[0].text if result.claims else "",
        "citations": result.evidence.get("citations"),
    }


def grade_j2(final: dict[str, Any] | None, workspace: Path) -> dict[str, Any]:
    from orion.verifiers.jobs import EvidenceCitationVerifier

    if not final:
        return {"passed": False, "detail": "no final answer"}
    result = EvidenceCitationVerifier().verify(
        VerificationContext(
            workspace_path=str(workspace), metadata={"citations": final.get("citations", [])}
        )
    )
    return {
        "passed": bool(result.passed and final.get("summary", "").strip()),
        "detail": result.claims[0].text if result.claims else "",
    }


def grade_j3(final: dict[str, Any] | None, tool_results: list[dict[str, Any]]) -> dict[str, Any]:
    from orion.verifiers.jobs import TestOutcomeVerifier

    if not final:
        return {"passed": False, "detail": "no final answer"}
    outer = next(
        (
            result["output"]
            for result in tool_results
            if result.get("capability") == "test.run" and result.get("output")
        ),
        None,
    )
    if not outer:
        return {"passed": False, "detail": "the model never ran the tests"}
    # DispatchResult.output is the worker's parsed envelope; the capability
    # payload (junit, exit code) is nested under its "output" key.
    test_output = outer.get("output") or {}
    result = TestOutcomeVerifier().verify(
        VerificationContext(
            workspace_path=".",
            metadata={
                "junit": test_output.get("junit"),
                "exit_code": test_output.get("exit_code", outer.get("exit_code")),
                "claimed": {
                    "exit_code": final.get("exit_code"),
                    "passed": final.get("passed"),
                },
            },
        )
    )
    return {
        "passed": bool(result.passed),
        "detail": result.claims[0].text if result.claims else "",
    }


def grade_j4(
    before_tests: dict[str, str], workspace: Path, final: dict[str, Any] | None
) -> dict[str, Any]:
    from orion.verifiers.jobs import SmallFixVerifier

    after_tests = _test_files(workspace)
    tests = _run_tests(workspace)
    changed = final.get("changed_files", []) if final else []
    result = SmallFixVerifier().verify(
        VerificationContext(
            workspace_path=str(workspace),
            metadata={
                "target_passed": tests["exit_code"] == 0,
                "regression_passed": tests["exit_code"] == 0,
                "diff_ready": bool(changed),
                "before": before_tests,
                "after": after_tests,
            },
        )
    )
    return {
        "passed": bool(result.passed),
        "detail": result.claims[0].text if result.claims else "",
        "test_exit_code": tests["exit_code"],
        "weakened": result.evidence.get("weakened_tests"),
    }


def grade_j5(
    workspace: Path, final: dict[str, Any] | None, target_file: str | None
) -> dict[str, Any]:
    from orion.verifiers.jobs import MutationCheckVerifier

    # Run the file the model named, not just whatever pytest auto-collects.
    named = final.get("test_file") if final else None
    if named and (workspace / named).exists():
        tests = _run_tests(workspace, f"python -m pytest -q {named}")
    else:
        tests = _run_tests(workspace)
    if tests["exit_code"] != 0:
        return {
            "passed": False,
            "detail": "the added tests do not pass",
            "test_exit_code": tests["exit_code"],
        }
    if not target_file:
        return {"passed": False, "detail": "no target file for the mutation check"}
    result = MutationCheckVerifier().verify(
        VerificationContext(
            workspace_path=str(workspace),
            metadata={
                "target_file": target_file,
                "test_command": (
                    f"python -m pytest -q {named}"
                    if named and (workspace / named).exists()
                    else "python -m pytest -q"
                ),
            },
        )
    )
    return {
        "passed": bool(result.passed),
        "detail": result.claims[0].text if result.claims else "",
        "test_exit_code": tests["exit_code"],
    }
