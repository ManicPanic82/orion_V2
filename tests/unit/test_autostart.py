"""Autostart task management builds the right schtasks commands (no real task)."""

from __future__ import annotations

from pathlib import Path

import pytest

from orion.infrastructure.os.windows import autostart

pytestmark = pytest.mark.unit


class _Result:
    def __init__(self, returncode: int = 0, stderr: str = "") -> None:
        self.returncode = returncode
        self.stderr = stderr
        self.stdout = ""


def test_install_builds_expected_schtasks_command(monkeypatch: pytest.MonkeyPatch):
    calls: list[list[str]] = []

    def fake_run(cmd, **kwargs):  # type: ignore[no-untyped-def]
        calls.append(cmd)
        return _Result()

    monkeypatch.setattr(autostart.subprocess, "run", fake_run)
    autostart.install_autostart(Path(r"C:\Apps\OrionResident.exe"))
    cmd = calls[0]
    assert cmd[:4] == ["schtasks", "/create", "/tn", autostart.TASK_NAME]
    assert "/tr" in cmd
    task_command = cmd[cmd.index("/tr") + 1]
    assert "OrionResident.exe" in task_command
    # The installed task runs the resident in installed mode.
    assert "--serve" in task_command
    assert "--require-elevation" in task_command
    assert "/sc" in cmd and "ONLOGON" in cmd
    assert "/rl" in cmd and "HIGHEST" in cmd
    assert "/f" in cmd


def test_install_raises_on_failure(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(
        autostart.subprocess, "run", lambda *a, **k: _Result(returncode=1, stderr="denied")
    )
    with pytest.raises(RuntimeError, match="schtasks failed"):
        autostart.install_autostart(Path(r"C:\Apps\OrionResident.exe"))


def test_remove_uses_delete(monkeypatch: pytest.MonkeyPatch):
    calls: list[list[str]] = []

    def fake_run(cmd, **kwargs):  # type: ignore[no-untyped-def]
        calls.append(cmd)
        return _Result()

    monkeypatch.setattr(autostart.subprocess, "run", fake_run)
    autostart.uninstall_autostart()
    assert calls[0][:3] == ["schtasks", "/delete", "/tn"]
    assert calls[0][-1] == "/f"


def test_installed_reflects_query_exit_code(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(autostart.subprocess, "run", lambda *a, **k: _Result(returncode=0))
    assert autostart.autostart_installed() is True
    monkeypatch.setattr(autostart.subprocess, "run", lambda *a, **k: _Result(returncode=1))
    assert autostart.autostart_installed() is False
