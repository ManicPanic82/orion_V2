"""Supervisor — owns Job Object, hotkey, tray, Stop (ROADMAP §5.5).

Stop order: (1) block dispatch (2) cancel generation (3) kill worker tree
(4) hold queued work + PERSIST stopped state (5) record/reconcile.
If resident doesn't respond in 2s, supervisor kills it too.
Stop works when UI is frozen/ tunnels closed. Stop reverses NOTHING.
"""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Callable
from contextlib import suppress
from pathlib import Path
from typing import Any


class StopController:
    """Persists stopped state so restart/logon does NOT resume work."""

    def __init__(self, stop_state_path: Path) -> None:
        self.stop_state_path = stop_state_path
        self._stopped = False
        self._lock = threading.Lock()
        # True if a previous session ended stopped
        if stop_state_path.exists():
            try:
                data = json.loads(stop_state_path.read_text(encoding="utf-8"))
                self._stopped = bool(data.get("stopped", False))
            except (json.JSONDecodeError, OSError):
                self._stopped = False

    def is_stopped(self) -> bool:
        with self._lock:
            return self._stopped

    def stop(
        self, *, interrupted: list[str] | None = None, unknown_actions: list[str] | None = None
    ) -> dict[str, Any]:
        """Execute §5.5 stop sequence; persist so restart stays stopped."""
        with self._lock:
            self._stopped = True
        state = {
            "stopped": True,
            "stopped_at": time.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "interrupted_objectives": interrupted or [],
            "unknown_actions": unknown_actions or [],
        }
        self.stop_state_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.stop_state_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(state), encoding="utf-8")
        tmp.replace(self.stop_state_path)
        return state

    def clear(self) -> None:
        """Explicit user resume — only path out of stopped state."""
        with self._lock:
            self._stopped = False
        with suppress(OSError):
            self.stop_state_path.unlink(missing_ok=True)


def stop_with_escalation(
    controller: StopController,
    *,
    resident_pid: int | None = None,
    worker_pids: list[int] | None = None,
    ack_within_s: float = 2.0,
    request_stop: Callable[[], None] | None = None,
    kill_resident: Callable[[int], None] | None = None,
    terminate_job: Callable[[], None] | None = None,
) -> dict[str, Any]:
    """Run the §5.5 sequence with 2-second kill escalation."""
    # 1. block dispatch (persisted flag read by gateway)
    controller.stop()
    # 2. cancel generation
    if request_stop is not None:
        request_stop()
    # 3. kill worker process tree
    if terminate_job is not None:
        terminate_job()
    # 4. hold queued work (persisted — above)
    # 5. reconcile happens on next bootstrap; escalate to kill if no ack
    if resident_pid is not None and kill_resident is not None:
        time.sleep(ack_within_s)
        # NOTE: real impl checks heartbeat/ack; stub escalates unconditionally
        kill_resident(resident_pid)
    return {"stopped": True, "persisted": True}
