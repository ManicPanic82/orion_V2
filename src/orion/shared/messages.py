"""Wire protocol messages — length-prefixed JSON envelopes.

Framing: 4-byte little-endian unsigned length + UTF-8 JSON.
Max control frame: 8 MiB. Larger payloads spill to disk with artifact_id.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class ErrorInfo:
    code: str
    message: str
    details: dict[str, Any] | None = None


@dataclass(frozen=True)
class Envelope:
    """Versioned, sequenced, acknowledged message envelope."""

    v: int  # == PROTOCOL_VERSION
    session_id: str
    type: str  # handshake | handshake_ack | command | response | event | error | ack
    name: str  # SubmitIntent, TaskStateChanged, etc.
    seq: int  # global monotonic event sequence; 0 for commands
    ts: str  # ISO-8601 UTC
    payload: dict[str, Any]
    msg_id: str = field(default_factory=lambda: uuid.uuid4().hex)
    reply_to: str | None = None
    error: ErrorInfo | None = None


# ──────────────────────────────────────────────────────────────────────
# Command names (client → resident)
# ──────────────────────────────────────────────────────────────────────


class CommandName:
    SUBMIT_INTENT = "SubmitIntent"
    CANCEL_TASK = "CancelTask"
    PAUSE = "Pause"
    RESUME = "Resume"
    REQUEST_STOP = "RequestStop"
    UNDO = "Undo"
    REQUEST_EXPORT = "RequestExport"
    GET_STATE = "GetState"
    RESYNC = "Resync"
    GET_ACTIVITY = "GetActivity"
    UPDATE_SETTINGS = "UpdateSettings"
    HEALTH = "Health"


# ──────────────────────────────────────────────────────────────────────
# Event names (resident → client, append-only outbox)
# ──────────────────────────────────────────────────────────────────────


class EventName:
    TASK_STATE_CHANGED = "TaskStateChanged"
    ACTION_RECORDED = "ActionRecorded"
    JOB_BRIEF_POSTED = "JobBriefPosted"
    NOTIFICATION = "Notification"
    VERIFICATION_REPORT = "VerificationReport"
    CONTEXT_USAGE = "ContextUsage"
    RECONCILED = "Reconciled"
    STOPPED = "Stopped"
    RUNTIME_HEALTH = "RuntimeHealth"


# ──────────────────────────────────────────────────────────────────────
# Payload shapes (validated by sender; receiver trusts schema)
# ──────────────────────────────────────────────────────────────────────

# SubmitIntent.payload:
# {
#   "intent": str,              # raw user text
#   "attachments": list[str]    # optional file/URL refs the user included
# }

# CancelTask.payload:
# {
#   "task_id": str,
#   "reason": str
# }

# Pause/Resume.payload:
# {
#   "objective_id": str | None  # None = pause all
# }

# RequestStop.payload:
# {
#   "hold_queued": bool,        # true = hold, false = cancel queued
#   "reason": str
# }

# Undo.payload:
# {
#   "action_id": str,
#   "type": "file" | "git"      # snapshot vs git state restore
# }

# Resync.payload:
# {
#   "last_applied_seq": int
# }

# GET_STATE / GET_ACTIVITY: empty payload


# ──────────────────────────────────────────────────────────────────────
# Event payload shapes
# ──────────────────────────────────────────────────────────────────────

# TaskStateChanged.payload:
# {
#   "task_id": str,
#   "objective_id": str,
#   "old_state": str,           # TaskState value
#   "new_state": str,           # TaskState value
#   "step": int | None,         # current step of N
#   "summary": str,             # one-line progress for UI
#   "verifier": str | None,     # verifier id if verifying
#   "evidence_ref": str | None, # artifact_id if evidence spilled
# }

# ActionRecorded.payload:
# {
#   "action_id": str,
#   "task_id": str,
#   "capability_id": str,
#   "capability_version": str,
#   "status": str,              # ActionStatus value
#   "args_hash": str,           # sha256 of canonical JSON args
#   "target": str | None,       # resolved real path
#   "precondition": dict | None,# e.g. {"path": "...", "sha256": "..."}
#   "evidence": dict | None,    # exit_code, hashes, counts, artifact_id
#   "reconciled_from": str | None, # if this record replaced UNKNOWN
# }

# JobBriefPosted.payload:
# {
#   "objective_id": str,
#   "plan": list[str],          # numbered plain-language steps
#   "expected_changes": list[str],
#   "limits": dict,             # time_s, max_steps, max_retries, token_budget
# }

# Notification.payload:
# {
#   "kind": "done" | "stuck" | "needs_you",
#   "objective_id": str,
#   "title": str,
#   "body": str,
#   "actionable": bool,         # clicking opens the objective
# }

# VerificationReport.payload:
# {
#   "task_id": str,
#   "verifier_id": str,
#   "passed": bool,
#   "claims": list[dict],       # {"source": "host|user", "text": "..."}
#   "evidence": dict,
# }

# ContextUsage.payload:
# {
#   "request_id": str,
#   "budget_tokens": int,
#   "prompt_tokens": int,
#   "completion_tokens": int,
#   "model_reported_prompt_tokens": int,
#   "model_reported_completion_tokens": int,
#   "delta": int,               # budget - (prompt + completion)
# }

# Reconciled.payload:
# {
#   "action_id": str,
#   "previous_status": "unknown",
#   "resolved_status": "succeeded" | "failed" | "blocked",
#   "method": "reobserve" | "idempotent_rerun" | "reconcile_fn" | "indeterminate",
# }

# Stopped.payload:
# {
#   "interrupted_objectives": list[str],
#   "unknown_actions": list[str],   # action_ids that could not be reconciled
#   "persisted": bool,              # stop state written to disk
# }

# RuntimeHealth.payload:
# {
#   "resident_pid": int,
#   "model_server": "healthy" | "degraded" | "unreachable",
#   "sqlite_version": str,
#   "sqlite_ok": bool,
#   "disk_free_mb": int,
#   "workers_alive": int,
# }
