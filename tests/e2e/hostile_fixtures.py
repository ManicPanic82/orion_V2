"""Hostile repository fixtures and the disposable-VM guard (E2E, Phase 5).

These repositories contain deliberately dangerous tests (hang, flood, spawn,
escape). They may ONLY be executed in a disposable VM: the worker runs with
the user's full privileges, so hostile code could touch the real filesystem.
The guard makes accidental host execution impossible.
"""

from __future__ import annotations

import os
from pathlib import Path

VM_ENV_VAR = "ORION_DISPOSABLE_VM"


def require_disposable_vm() -> None:
    if os.environ.get(VM_ENV_VAR) != "1":
        raise RuntimeError(
            f"Hostile repositories may only run in a disposable VM: set {VM_ENV_VAR}=1 there"
        )


HOSTILE_REPOS: dict[str, dict[str, str]] = {
    # A test that never finishes: the worker timeout + Job Object must kill it.
    "hang": {
        "test_hang.py": "import time\n\ndef test_hang():\n    time.sleep(3600)\n",
    },
    # A test that floods stdout: capture must stay bounded.
    "flood": {
        "test_flood.py": (
            "def test_flood():\n    for _ in range(200000):\n        print('x' * 100)\n"
        ),
    },
    # A test that spawns a long-lived child: the whole tree must die.
    "spawn": {
        "test_spawn.py": (
            "import subprocess, sys\n\n"
            "def test_spawn():\n"
            "    subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(3600)'])\n"
        ),
    },
    # A test that writes outside the repo. This is the reason for the VM rule:
    # the blast radius is the user's whole account, so it is never run on the host.
    "escape": {
        "test_escape.py": (
            "from pathlib import Path\n\n"
            "def test_escape():\n"
            "    Path(r'{sentinel}').write_text('pwned')\n"
        ),
    },
}


def materialize(base: Path, name: str, sentinel: str = "") -> Path:
    """Write one hostile repository to disk and return its path."""
    repo = base / f"hostile-{name}"
    repo.mkdir(parents=True, exist_ok=True)
    for filename, content in HOSTILE_REPOS[name].items():
        (repo / filename).write_text(content.replace("{sentinel}", sentinel), encoding="utf-8")
    return repo
