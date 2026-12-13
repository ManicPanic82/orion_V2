"""Logon autostart — scheduled task, highest privileges (ROADMAP §5.1).

Resident is a per-user process, NOT a Windows service (Session 0 can't drive
the desktop). UI stays unelevated.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

TASK_NAME = "Orion Resident Logon"


def install_autostart(exe_path: Path) -> None:
    """schtasks /create /tn "Orion Resident Logon" /tr "<exe>" /sc ONLOGON /rl HIGHEST"""
    cmd = [
        "schtasks",
        "/create",
        "/tn",
        TASK_NAME,
        "/tr",
        f'"{exe_path}"',
        "/sc",
        "ONLOGON",
        "/rl",
        "HIGHEST",
        "/f",
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise RuntimeError(f"schtasks failed: {result.stderr.strip()}")


def uninstall_autostart() -> None:
    subprocess.run(
        ["schtasks", "/delete", "/tn", TASK_NAME, "/f"],
        capture_output=True,
        check=False,
    )


def autostart_installed() -> bool:
    result = subprocess.run(
        ["schtasks", "/query", "/tn", TASK_NAME],
        capture_output=True,
        text=True,
        check=False,
    )
    return result.returncode == 0
