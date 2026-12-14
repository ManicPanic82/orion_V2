"""J5 mutation check runs the tests in a disposable copy."""

from __future__ import annotations

from pathlib import Path

import pytest

from orion.domain.models import VerificationContext
from orion.verifiers.jobs import MutationCheckVerifier

pytestmark = pytest.mark.integration


def _project(tmp_path: Path, test_body: str) -> Path:
    project = tmp_path / "project"
    project.mkdir()
    (project / "calc.py").write_text("def is_zero(n):\n    return n == 0\n", encoding="utf-8")
    (project / "test_calc.py").write_text(test_body, encoding="utf-8")
    return project


def _ctx(project: Path) -> VerificationContext:
    return VerificationContext(
        workspace_path=str(project),
        metadata={"target_file": "calc.py", "test_command": "python -m pytest -q"},
    )


def test_mutation_detected_when_tests_cover_the_behaviour(tmp_path: Path):
    project = _project(
        tmp_path,
        "from calc import is_zero\n\ndef test_zero():\n    assert is_zero(0)\n",
    )
    result = MutationCheckVerifier().verify(_ctx(project))
    assert result.passed is True
    assert "detected" in result.claims[0].text


def test_mutation_not_detected_when_tests_are_weak(tmp_path: Path):
    project = _project(tmp_path, "def test_nothing():\n    assert True\n")
    result = MutationCheckVerifier().verify(_ctx(project))
    assert result.passed is False
    assert "NOT detected" in result.claims[0].text


def test_original_workspace_is_untouched(tmp_path: Path):
    project = _project(
        tmp_path,
        "from calc import is_zero\n\ndef test_zero():\n    assert is_zero(0)\n",
    )
    original = (project / "calc.py").read_text(encoding="utf-8")
    MutationCheckVerifier().verify(_ctx(project))
    assert (project / "calc.py").read_text(encoding="utf-8") == original
