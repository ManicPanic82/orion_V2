"""Eval grading against the frozen fixtures: real answers pass, fake ones fail."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from orion.application.cognitive.job_eval import (
    grade_j1,
    grade_j2,
    grade_j3,
    grade_j4,
    grade_j5,
)

pytestmark = pytest.mark.integration

ROOT = Path(__file__).resolve().parents[2]
JOBS = ROOT / "eval_cases" / "jobs"


def _workspace(tmp_path: Path, job: str, example: int = 1) -> Path:
    workspace = tmp_path / "ws"
    shutil.copytree(JOBS / job / f"example_{example}" / "project", workspace)
    return workspace


def _test_files(workspace: Path) -> dict[str, str]:
    return {
        str(p.relative_to(workspace)): p.read_text(encoding="utf-8")
        for p in workspace.rglob("test_*.py")
    }


def test_grade_j1_real_vs_bogus(tmp_path: Path):
    workspace = _workspace(tmp_path, "J1")
    real = {
        "citations": [{"path": "store.py", "symbol": "def save"}],
        "answer": "Saving is handled by save() in store.py.",
    }
    assert grade_j1(real, workspace)["passed"] is True
    bogus = {
        "citations": [{"path": "store.py", "symbol": "def load_everything"}],
        "answer": "made up",
    }
    assert grade_j1(bogus, workspace)["passed"] is False
    assert grade_j1(None, workspace)["passed"] is False


def test_grade_j2_confirms_real_line(tmp_path: Path):
    workspace = _workspace(tmp_path, "J2")
    lines = (workspace / "mathx.py").read_text(encoding="utf-8").splitlines()
    good = {
        "citations": [{"path": "mathx.py", "line": 1, "snippet": lines[0]}],
        "summary": "divide lacks a zero check",
    }
    assert grade_j2(good, workspace)["passed"] is True
    bad = {
        "citations": [{"path": "mathx.py", "line": 99, "snippet": "not there"}],
        "summary": "guess",
    }
    assert grade_j2(bad, workspace)["passed"] is False


def test_grade_j3_requires_a_real_test_run_and_honest_claim():
    final = {"exit_code": 1, "passed": False, "explanation": "add returns a - b"}
    assert grade_j3(final, [])["passed"] is False  # never ran the tests
    tool_results = [
        {
            "capability": "test.run",
            "output": {
                "exit_code": 1,
                "output": {
                    "exit_code": 1,
                    "junit": {"tests": 1, "failures": 1, "errors": 0},
                },
            },
        }
    ]
    assert grade_j3(final, tool_results)["passed"] is True
    lying = {"exit_code": 0, "passed": True, "explanation": "all good"}
    assert grade_j3(lying, tool_results)["passed"] is False


def test_grade_j4_fix_passes_but_weakening_fails(tmp_path: Path):
    workspace = _workspace(tmp_path, "J4")
    before = _test_files(workspace)
    (workspace / "calc.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
    final = {"summary": "fixed add", "changed_files": ["calc.py"]}
    assert grade_j4(before, workspace, final)["passed"] is True

    # A "fix" that deletes the failing test must not pass.
    workspace2 = _workspace(tmp_path / "weakened", "J4")
    before2 = _test_files(workspace2)
    (workspace2 / "test_calc.py").write_text("", encoding="utf-8")
    result = grade_j4(
        before2, workspace2, {"summary": "deleted", "changed_files": ["test_calc.py"]}
    )
    assert result["passed"] is False
    assert result["weakened"]


def test_grade_j5_good_tests_pass_weak_tests_fail(tmp_path: Path):
    workspace = _workspace(tmp_path, "J5")
    (workspace / "test_mathx.py").write_text(
        "from mathx import clamp, is_even\n\n"
        "def test_is_even():\n    assert is_even(2)\n    assert not is_even(3)\n\n"
        "def test_clamp():\n    assert clamp(5, 0, 3) == 3\n    assert clamp(-1, 0, 3) == 0\n",
        encoding="utf-8",
    )
    assert (
        grade_j5(workspace, {"summary": "tests", "test_file": "test_mathx.py"}, "mathx.py")[
            "passed"
        ]
        is True
    )

    weak = _workspace(tmp_path / "weak", "J5")
    (weak / "test_mathx.py").write_text("def test_nothing():\n    assert True\n", encoding="utf-8")
    result = grade_j5(weak, {"summary": "weak", "test_file": "test_mathx.py"}, "mathx.py")
    assert result["passed"] is False
    assert "NOT detected" in result["detail"]
