"""UI-side resident client.

The UI is unelevated and NEVER opens SQLite: it asks the resident over the
DACL pipe and displays the answer. Failures degrade to "not connected".
"""

from __future__ import annotations

from typing import Any

import pywintypes

from orion.infrastructure.ipc.pipe import DEFAULT_PIPE_NAME
from orion.resident.service import open_session


def fetch_status(
    pipe_name: str = DEFAULT_PIPE_NAME, timeout_s: float = 1.0
) -> dict[str, Any] | None:
    """Return the resident status payload, or None when it is not running."""
    try:
        with open_session(pipe_name, timeout_s) as client:
            client.send({"op": "status"})
            response: dict[str, Any] = client.recv()
            return response
    except (OSError, RuntimeError, pywintypes.error):
        return None


def stop_all(pipe_name: str = DEFAULT_PIPE_NAME, timeout_s: float = 2.0) -> bool:
    """Ask the resident to persist the stopped state (Stop button path)."""
    try:
        with open_session(pipe_name, timeout_s) as client:
            client.send({"op": "stop"})
            return bool(client.recv().get("ok"))
    except (OSError, RuntimeError, pywintypes.error):
        return False
