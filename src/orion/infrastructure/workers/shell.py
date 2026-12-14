"""Process execution primitives shared by capabilities and verifiers.

Commands run as process trees with a hard timeout; on timeout the whole
tree is killed (taskkill /T on Windows). Output bounding lives here too so
every consumer applies the same rule.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from typing import Any

_CREATE_NO_WINDOW = 0x08000000


def kill_tree(proc: subprocess.Popen[bytes]) -> None:
    """Kill the whole process tree (Orion targets Windows)."""
    subprocess.run(
        ["taskkill", "/T", "/F", "/PID", str(proc.pid)],
        capture_output=True,
        check=False,
        timeout=15,
    )


def run_captured(command: str, *, cwd: Path, timeout_s: float) -> dict[str, Any]:
    """Run a command tree with a hard timeout. Returns raw (unbounded) output."""
    proc = subprocess.Popen(
        command,
        shell=True,
        cwd=str(cwd),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        creationflags=_CREATE_NO_WINDOW if sys.platform == "win32" else 0,
    )
    timed_out = False
    try:
        out_b, err_b = proc.communicate(timeout=timeout_s)
    except subprocess.TimeoutExpired:
        timed_out = True
        kill_tree(proc)
        out_b, err_b = proc.communicate()
    return {
        "exit_code": proc.returncode if proc.returncode is not None else -1,
        "stdout": out_b.decode("utf-8", "replace"),
        "stderr": err_b.decode("utf-8", "replace"),
        "timed_out": timed_out,
    }


def limit_text(text: str, max_bytes: int) -> tuple[str, bool]:
    """Bound output by bytes without splitting a UTF-8 sequence."""
    encoded = text.encode("utf-8", "replace")
    if len(encoded) <= max_bytes:
        return text, False
    return encoded[:max_bytes].decode("utf-8", "replace") + "\n[TRUNCATED]", True
