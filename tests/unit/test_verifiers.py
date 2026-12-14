"""Host verifiers: the capability report is checked against the real workspace."""

from __future__ import annotations

from pathlib import Path

import pytest

from orion.domain.models import VerificationContext
from orion.verifiers.base import FileListCountsVerifier, default_registry

pytestmark = pytest.mark.unit


def _ctx(root: Path, expected: list[str]) -> VerificationContext:
    return VerificationContext(workspace_path=str(root), metadata={"expected_files": expected})


def test_verifier_accepts_true_report(tmp_path: Path):
    (tmp_path / "a.txt").write_text("x", encoding="utf-8")
    result = FileListCountsVerifier().verify(_ctx(tmp_path, ["a.txt"]))
    assert result.passed is True
    assert result.level.value == "deterministic"


def test_verifier_rejects_over_report(tmp_path: Path):
    (tmp_path / "a.txt").write_text("x", encoding="utf-8")
    result = FileListCountsVerifier().verify(_ctx(tmp_path, ["a.txt", "ghost.txt"]))
    assert result.passed is False
    assert result.evidence["expected_count"] == 2
    assert result.evidence["actual_count"] == 1


def test_verifier_rejects_under_report(tmp_path: Path):
    (tmp_path / "a.txt").write_text("x", encoding="utf-8")
    (tmp_path / "b.txt").write_text("y", encoding="utf-8")
    result = FileListCountsVerifier().verify(_ctx(tmp_path, ["a.txt"]))
    assert result.passed is False


def test_verifier_ignores_git_and_pycache(tmp_path: Path):
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / "config").write_text("z", encoding="utf-8")
    (tmp_path / "__pycache__").mkdir()
    (tmp_path / "__pycache__" / "m.pyc").write_text("z", encoding="utf-8")
    (tmp_path / "real.py").write_text("x", encoding="utf-8")
    result = FileListCountsVerifier().verify(_ctx(tmp_path, ["real.py"]))
    assert result.passed is True


def test_default_verifier_registry():
    assert "file_list_counts" in default_registry()
