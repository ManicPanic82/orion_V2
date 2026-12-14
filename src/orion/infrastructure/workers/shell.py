"""Process execution primitives shared by capabilities and verifiers.

Commands run as process trees with a hard timeout; on timeout the whole
tree is killed (taskkill /T on Windows). Output goes to temporary files
(not pipes), so a flooding command can neither deadlock the reader nor
exhaust memory: only a bounded prefix is read back.
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

_CREATE_NO_WINDOW = 0x08000000
TRUNCATION_MARKER = b"\n[TRUNCATED]"


def kill_tree(proc: subprocess.Popen[bytes]) -> None:
    """Kill the whole process tree (Orion targets Windows)."""
    subprocess.run(
        ["taskkill", "/T", "/F", "/PID", str(proc.pid)],
        capture_output=True,
        check=False,
        timeout=15,
    )


def _read_bounded(handle: Any, limit: int | None) -> tuple[str, bool]:
    handle.seek(0)
    if limit is None:
        return handle.read().decode("utf-8", "replace"), False
    data = handle.read(limit + 1)
    if len(data) <= limit:
        return data.decode("utf-8", "replace"), False
    return (
        data[:limit].decode("utf-8", "replace") + TRUNCATION_MARKER.decode(),
        True,
    )


def run_captured(
    command: str,
    *,
    cwd: Path,
    timeout_s: float,
    max_stdout: int | None = None,
    max_stderr: int | None = None,
) -> dict[str, Any]:
    """Run a command tree with a hard timeout and bounded output capture."""
    with (
        tempfile.TemporaryFile() as out_file,
        tempfile.TemporaryFile() as err_file,
    ):
        proc = subprocess.Popen(
            command,
            shell=True,
            cwd=str(cwd),
            stdin=subprocess.DEVNULL,
            stdout=out_file,
            stderr=err_file,
            creationflags=_CREATE_NO_WINDOW if sys.platform == "win32" else 0,
        )
        timed_out = False
        try:
            proc.wait(timeout=timeout_s)
        except subprocess.TimeoutExpired:
            timed_out = True
            kill_tree(proc)
            proc.wait(timeout=30)
        stdout, out_truncated = _read_bounded(out_file, max_stdout)
        stderr, err_truncated = _read_bounded(err_file, max_stderr)
    return {
        "exit_code": proc.returncode if proc.returncode is not None else -1,
        "stdout": stdout,
        "stderr": stderr,
        "timed_out": timed_out,
        "truncated": out_truncated or err_truncated,
    }


def limit_text(text: str, max_bytes: int) -> tuple[str, bool]:
    """Bound already-captured output by bytes without splitting a UTF-8 sequence."""
    encoded = text.encode("utf-8", "replace")
    if len(encoded) <= max_bytes:
        return text, False
    return encoded[:max_bytes].decode("utf-8", "replace") + "\n[TRUNCATED]", True
