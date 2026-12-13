"""UI-side resident client and monitor.

The UI is unelevated and NEVER opens SQLite: it asks the resident over the
DACL pipe and displays the answer. A failed poll degrades to
"not connected" and the next poll reconnects, resyncing from the last
applied event seq so the displayed state is accurate.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any

from orion.config import resident_pipe_name
from orion.infrastructure.ipc.pipe import PIPE_ERROR
from orion.infrastructure.ipc.session import open_session


@dataclass
class ResidentState:
    connected: bool = False
    status: dict[str, Any] | None = None
    events: list[dict[str, Any]] = field(default_factory=list)
    last_seq: int = 0


def poll_once(pipe_name: str, last_seq: int = 0, limit: int = 500) -> ResidentState:
    """One connection: read status, then events after ``last_seq``."""
    try:
        with open_session(pipe_name, timeout_s=0.3) as client:
            client.send({"op": "status"})
            status: dict[str, Any] = client.recv()
            client.send({"op": "events", "seq": last_seq, "limit": limit})
            events_response: dict[str, Any] = client.recv()
    except (OSError, RuntimeError, PIPE_ERROR):
        return ResidentState(connected=False, last_seq=last_seq)
    events: list[dict[str, Any]] = events_response.get("events", [])
    return ResidentState(
        connected=True,
        status=status,
        events=events,
        last_seq=events[-1]["seq"] if events else last_seq,
    )


class ResidentMonitor:
    """Holds the resync cursor across polls (reconnect-safe)."""

    def __init__(self, pipe_name: str | None = None, limit: int = 500) -> None:
        self.pipe_name = pipe_name or resident_pipe_name()
        self.limit = limit
        self.last_seq = 0

    def poll(self) -> ResidentState:
        state = poll_once(self.pipe_name, self.last_seq, self.limit)
        self.last_seq = state.last_seq
        return state


def send_op(
    op: str, pipe_name: str | None = None, timeout_s: float = 2.0, **fields: Any
) -> dict[str, Any] | None:
    """Send one control op to the resident; None when it is not reachable."""
    try:
        with open_session(pipe_name or resident_pipe_name(), timeout_s) as client:
            client.send({"op": op, **fields})
            response: dict[str, Any] = client.recv()
            return response
    except (OSError, RuntimeError, PIPE_ERROR):
        return None


def stop_all(pipe_name: str | None = None, timeout_s: float = 2.0) -> bool:
    """Ask the resident to persist the stopped state (Stop button path)."""
    response = send_op("stop", pipe_name, timeout_s)
    return bool(response and response.get("ok"))


class ChatClient:
    """One poll-based chat turn over the resident pipe."""

    def __init__(self, pipe_name: str | None = None) -> None:
        self.pipe_name = pipe_name or resident_pipe_name()
        self.request_id = uuid.uuid4().hex
        self.cursor = 0
        self.state = "idle"  # idle | running | done | error | cancelled
        self.conversation_id: str | None = None
        self.error: str | None = None
        self.usage: dict[str, Any] = {}

    def start(self, message: str, conversation_id: str | None = None) -> bool:
        response = send_op(
            "chat_start",
            self.pipe_name,
            timeout_s=1.0,
            request_id=self.request_id,
            message=message,
            conversation_id=conversation_id,
        )
        if not response or not response.get("ok"):
            self.state = "error"
            self.error = str((response or {}).get("error", "resident not reachable"))
            return False
        self.state = "running"
        return True

    def poll(self) -> list[str]:
        response = send_op(
            "chat_poll",
            self.pipe_name,
            timeout_s=1.0,
            request_id=self.request_id,
            cursor=self.cursor,
        )
        if not response or not response.get("ok"):
            self.state = "error"
            self.error = str((response or {}).get("error", "resident not reachable"))
            return []
        self.cursor = int(response["cursor"])
        self.state = str(response["state"])
        self.conversation_id = response.get("conversation_id") or self.conversation_id
        self.error = response.get("error")
        self.usage = response.get("usage") or {}
        chunks: list[str] = response["chunks"]
        return chunks

    def cancel(self) -> None:
        send_op("cancel", self.pipe_name, timeout_s=1.0, request_id=self.request_id)
