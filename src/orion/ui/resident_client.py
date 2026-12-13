"""UI-side resident client.

The UI is unelevated and NEVER opens SQLite: it asks the resident over the
DACL pipe and displays the answer. Failures degrade to "not connected".
"""

from __future__ import annotations

from typing import Any

from orion.config import resident_pipe_name
from orion.infrastructure.ipc.pipe import PIPE_ERROR
from orion.infrastructure.ipc.session import open_session


def fetch_status(pipe_name: str | None = None, timeout_s: float = 1.0) -> dict[str, Any] | None:
    """Return the resident status payload, or None when it is not running."""
    try:
        with open_session(pipe_name or resident_pipe_name(), timeout_s) as client:
            client.send({"op": "status"})
            response: dict[str, Any] = client.recv()
            return response
    except (OSError, RuntimeError, PIPE_ERROR):
        return None


def stop_all(pipe_name: str | None = None, timeout_s: float = 2.0) -> bool:
    """Ask the resident to persist the stopped state (Stop button path)."""
    try:
        with open_session(pipe_name or resident_pipe_name(), timeout_s) as client:
            client.send({"op": "stop"})
            return bool(client.recv().get("ok"))
    except (OSError, RuntimeError, PIPE_ERROR):
        return False
