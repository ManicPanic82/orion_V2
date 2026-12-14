"""Stop path owned by the supervisor (ROADMAP §5.5).

Order: persist stopped state FIRST (survives restart), ask the resident to
stop (bounded ack), and if it does not ack in time terminate the resident's
Job Object. Total budget is under 2 s by construction (ack deadline 1 s by
default), independent of the UI (which may be frozen) and of the resident
being responsive.
"""

from __future__ import annotations

import threading
import time
from typing import Any

from orion.infrastructure.ipc.pipe import PIPE_ERROR
from orion.infrastructure.ipc.session import open_session
from orion.supervisor.resident_process import ResidentProcess
from orion.supervisor.stop_controller import StopController

DEFAULT_ACK_TIMEOUT_S = 1.0


def _try_ack(pipe_name: str, timeout_s: float) -> bool:
    """Request stop over the pipe; False unless an ack arrives in time."""
    result = {"acked": False}

    def attempt() -> None:
        try:
            with open_session(pipe_name, timeout_s=timeout_s) as client:
                client.send({"op": "stop"})
                result["acked"] = bool(client.recv().get("ok"))
        except (OSError, RuntimeError, PIPE_ERROR):
            pass

    thread = threading.Thread(target=attempt, name="orion-stop-ack", daemon=True)
    thread.start()
    thread.join(timeout_s)
    return result["acked"] and not thread.is_alive()


def stop_resident(
    *,
    stop_controller: StopController,
    resident: ResidentProcess | None,
    pipe_name: str,
    ack_timeout_s: float = DEFAULT_ACK_TIMEOUT_S,
) -> dict[str, Any]:
    """Persist Stop, try a bounded cooperative ack, then kill the job tree."""
    started = time.monotonic()
    stop_controller.stop()  # persisted first; restart stays stopped
    acked = _try_ack(pipe_name, ack_timeout_s)
    terminated = False
    if not acked and resident is not None:
        resident.terminate()
        terminated = True
    elapsed = time.monotonic() - started
    return {
        "stopped": True,
        "acked": acked,
        "terminated": terminated,
        "elapsed_s": round(elapsed, 3),
        "persisted": stop_controller.is_stopped(),
        "within_2s": elapsed < 2.0,
    }
