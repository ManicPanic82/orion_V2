"""Git capabilities: snapshot/diff of a real repository, including uncommitted."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from orion.capabilities.git_tools import GitDiff, GitSnapshot

pytestmark = pytest.mark.integration


def _git(repo: Path, *args: str) -> str:
    result = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, check=True)
    return result.stdout


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    path = tmp_path / "repo"
    path.mkdir()
    _git(path, "init", "-b", "main")
    _git(path, "config", "user.email", "test@example.invalid")
    _git(path, "config", "user.name", "Orion Test")
    (path / "a.txt").write_text("v1\n", encoding="utf-8")
    _git(path, "add", "a.txt")
    _git(path, "commit", "-m", "initial")
    return path


def test_snapshot_clean_repo(repo: Path):
    result = GitSnapshot()({"path": str(repo)})
    assert result.success
    output = result.output
    assert len(output["head"]) == 40
    assert output["branch"] == "main"
    assert output["dirty"] is False
    assert output["staged"] == [] and output["unstaged"] == [] and output["untracked"] == []


def test_snapshot_detects_uncommitted_and_untracked(repo: Path):
    (repo / "a.txt").write_text("v2\n", encoding="utf-8")
    (repo / "new.txt").write_text("new\n", encoding="utf-8")
    output = GitSnapshot()({"path": str(repo)}).output
    assert output["dirty"] is True
    assert "a.txt" in output["unstaged"]
    assert "new.txt" in output["untracked"]


def test_snapshot_detects_staged(repo: Path):
    (repo / "a.txt").write_text("v2\n", encoding="utf-8")
    _git(repo, "add", "a.txt")
    output = GitSnapshot()({"path": str(repo)}).output
    assert "a.txt" in output["staged"]


def test_diff_contains_changes(repo: Path):
    (repo / "a.txt").write_text("v2\n", encoding="utf-8")
    result = GitDiff()({"path": str(repo)})
    assert result.success
    assert "-v1" in result.output["diff"]
    assert "+v2" in result.output["diff"]
    assert result.output["truncated"] is False


def test_snapshot_finds_repo_from_subdirectory(repo: Path):
    sub = repo / "nested" / "dir"
    sub.mkdir(parents=True)
    result = GitSnapshot()({"path": str(sub)})
    assert result.success
    assert result.output["branch"] == "main"


def test_not_a_repository(tmp_path: Path):
    result = GitSnapshot()({"path": str(tmp_path)})
    assert result.success is False
    assert "Not a git repository" in result.error
