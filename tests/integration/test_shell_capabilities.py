"""Shell and test-run capabilities: exit codes, output limits, tree cleanup."""

from __future__ import annotations

import sys
import time
from pathlib import Path

import pytest

from orion.capabilities.shell_tools import ShellExec
from orion.capabilities.test_tools import TestRun, parse_junit
from orion.infrastructure.workers.shell import limit_text

pytestmark = pytest.mark.integration


def test_shell_success_and_exit_code(tmp_path: Path):
    result = ShellExec()({"command": "echo hello", "cwd": str(tmp_path)})
    assert result.success
    assert "hello" in result.output["stdout"]
    assert result.output["exit_code"] == 0


def test_shell_failure_exit_code(tmp_path: Path):
    result = ShellExec()({"command": "exit 3", "cwd": str(tmp_path)})
    assert result.success is False
    assert result.output["exit_code"] == 3


def test_shell_timeout_kills_process_tree(tmp_path: Path):
    started = time.monotonic()
    result = ShellExec()(
        {
            "command": f'"{sys.executable}" -c "import subprocess,sys,time; '
            "subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)']); "
            'time.sleep(60)"',
            "cwd": str(tmp_path),
            "timeout_ms": 1000,
        }
    )
    elapsed = time.monotonic() - started
    assert result.success is False
    assert result.output["timed_out"] is True
    assert elapsed < 30  # taskkill cleaned the tree promptly


def test_shell_missing_cwd(tmp_path: Path):
    result = ShellExec()({"command": "echo x", "cwd": str(tmp_path / "nope")})
    assert result.success is False
    assert "not found" in result.error.lower()


def test_output_limiting_is_byte_bounded():
    text, truncated = limit_text("x" * 100, 10)
    assert truncated is True
    assert text.startswith("x" * 10)
    assert "TRUNCATED" in text
    same, truncated_again = limit_text("short", 10)
    assert truncated_again is False
    assert same == "short"


def test_test_run_parses_junit(tmp_path: Path):
    project = tmp_path / "project"
    project.mkdir()
    (project / "test_sample.py").write_text(
        "def test_pass():\n    assert True\n\ndef test_fail():\n    assert False\n",
        encoding="utf-8",
    )
    result = TestRun()({"path": str(project)})
    assert result.success is False  # one test fails
    junit = result.output["junit"]
    assert junit is not None
    assert junit["tests"] == 2
    assert junit["failures"] == 1
    assert any("test_fail" in case for case in junit["failed_cases"])
    assert result.output["exit_code"] != 0


def test_parse_junit_missing_file(tmp_path: Path):
    assert parse_junit(tmp_path / "missing.xml")["tests"] == 0


def test_flooding_output_is_bounded(tmp_path: Path):
    from orion.infrastructure.workers.shell import run_captured

    run = run_captured(
        f'"{sys.executable}" -c "print(chr(120) * 200000)"',
        cwd=tmp_path,
        timeout_s=60,
        max_stdout=1000,
        max_stderr=1000,
    )
    assert run["exit_code"] == 0
    assert run["truncated"] is True
    assert len(run["stdout"]) <= 1100  # bounded prefix + marker
