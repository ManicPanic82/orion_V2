"""ULID-style IDs — sortable, collision-resistant, no central coordinator.

Uses uuid7 (timestamp + random) via uuid module's uuid4 for simplicity;
replace with proper ULID if ordering becomes critical.
"""

from __future__ import annotations

import time
import uuid


def new_id(prefix: str = "") -> str:
    """Generate a new unique ID with optional prefix.

    Format: <prefix><timestamp_hex><random_hex> — sortable by time.
    """
    ts = int(time.time() * 1000)  # millis
    ts_hex = format(ts, "012x")
    rand = uuid.uuid4().hex[:8]
    return f"{prefix}{ts_hex}{rand}"


def new_objective_id() -> str:
    return new_id("obj_")


def new_task_id() -> str:
    return new_id("tsk_")


def new_action_id() -> str:
    return new_id("act_")


def new_snapshot_id() -> str:
    return new_id("snap_")


def new_artifact_id() -> str:
    return new_id("art_")


def new_memory_id() -> str:
    return new_id("mem_")


def new_session_id() -> str:
    return new_id("ses_")


def new_run_id() -> str:
    return new_id("run_")


def new_case_id() -> str:
    return new_id("case_")


def new_conversation_id() -> str:
    return new_id("cnv_")


def new_message_id() -> str:
    return new_id("msg_")
