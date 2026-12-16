"""ResidentRuntime — one asyncio loop owning scheduling, workers and control.

Threading model:

- the asyncio loop runs in the resident's main thread;
- the pipe service runs in a daemon thread and calls the thread-safe
  control methods (status/health/pause/resume/stop/shutdown/events);
- capability workers run the blocking subprocess runner in the loop's
  default executor (``asyncio.to_thread``), capped by
  ``resources.max_workers``.

Durable state lives in SQLite: the scheduler queue and the event outbox.
Job completion and its event commit in one transaction.
"""

from __future__ import annotations

import asyncio
import json
import os
import sqlite3
import sys
import threading
import time
from contextlib import suppress
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

from orion.application.cognitive.context_budget import ContextBudget
from orion.application.cognitive.request_builder import HistoryTurn, build_request
from orion.application.gateway.action_gateway import ActionGateway
from orion.application.ports.model import ModelProvider
from orion.application.proactive.policy import (
    Initiative,
    ProactiveGovernor,
    ProactivePolicy,
    QuietHours,
)
from orion.application.resource.manager import ActivityTracker, ResourceGovernor
from orion.application.routing.router import ModelRouter, RoutingPolicy
from orion.capabilities.registry import CapabilityRegistry, default_registry
from orion.config import OrionConfig
from orion.domain.action import ActionRecord
from orion.domain.models import Budgets, DomainEvent, Limits, ModelProfile
from orion.infrastructure.ipc.pipe import PIPE_ERROR, PipeClient
from orion.infrastructure.os.windows.notify import (
    NOTIFY_DONE,
    NOTIFY_NEEDS_YOU,
    NOTIFY_STUCK,
    Notification,
    Notifier,
)
from orion.infrastructure.os.windows.stay_awake import StayAwake, is_low_battery
from orion.infrastructure.persistence.sqlite.backup import ensure_restore_drill
from orion.infrastructure.persistence.sqlite.conversations import ConversationStore
from orion.infrastructure.persistence.sqlite.documents import DocumentStore
from orion.infrastructure.persistence.sqlite.event_journal import EventJournal, append_event
from orion.infrastructure.persistence.sqlite.experiences import ExperienceStore
from orion.infrastructure.persistence.sqlite.memories import MemoryStore
from orion.infrastructure.persistence.sqlite.migrations import get_schema_version
from orion.infrastructure.persistence.sqlite.model_profiles import ModelProfileStore
from orion.infrastructure.persistence.sqlite.proactive import ProactiveLogStore
from orion.infrastructure.persistence.sqlite.project_notes import ProjectNoteStore
from orion.infrastructure.persistence.sqlite.scheduled_jobs import (
    ScheduledJobRecord,
    SqliteScheduler,
)
from orion.infrastructure.persistence.sqlite.skills import SkillStore
from orion.infrastructure.persistence.sqlite.snapshots import SnapshotStore
from orion.infrastructure.persistence.sqlite.uow import UnitOfWork
from orion.infrastructure.workers.runner import ProcessWorker, WorkerResult
from orion.resident.memory_service import MemoryService
from orion.resident.objective_runner import ObjectiveRunner
from orion.resident.service import ResidentService
from orion.resident.task_engine import StepSpec, TaskEngine
from orion.shared.enums import MemoryKind, SourceLabel
from orion.shared.safety import SafetyLevel
from orion.supervisor.stop_controller import StopController
from orion.verifiers import base as verifiers_base
from orion.verifiers.base import Verifier

TICK_SECONDS = 0.2
MAX_IDLE_TICK_SECONDS = 1.0  # back off when idle: keeps resident <1% CPU
MAX_EVENT_OUTPUT_CHARS = 2000
CHAT_SYSTEM_PROMPT = (
    "You are Orion, a local AI companion and computer resident. Be direct, "
    "honest and concise. Never claim you did something on the computer unless "
    "a host tool result says so."
)


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


@dataclass
class ChatSession:
    """One in-flight chat turn, polled by the client."""

    request_id: str
    cancel: threading.Event = field(default_factory=threading.Event)
    chunks: list[str] = field(default_factory=list)
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    state: str = "running"  # running | done | error | cancelled
    error: str | None = None
    conversation_id: str | None = None
    usage: dict[str, Any] = field(default_factory=dict)
    finish_reason: str = "stop"


class ResidentRuntime:
    """The resident's asyncio loop and its control plane."""

    def __init__(
        self,
        config: OrionConfig,
        db_path: Path,
        stop_state_path: Path,
        pipe_name: str | None = None,
        install_key: bytes | None = None,
        worker_module_root: str = "orion.capabilities",
        model: ModelProvider | None = None,
    ) -> None:
        self.config = config
        self.db_path = db_path
        self.stop_state_path = stop_state_path
        self.pipe_name = pipe_name or config.ipc.pipe_name
        self.install_key = install_key
        self.worker_module_root = worker_module_root
        self.model = model
        self.scheduler = SqliteScheduler(db_path)
        self.journal = EventJournal(db_path)
        self.conversations = ConversationStore(db_path)
        self.project_notes = ProjectNoteStore(db_path)
        self.memories = MemoryStore(db_path)
        self.memory_service = MemoryService(self.memories)
        self.documents = DocumentStore(db_path)
        self.experiences = ExperienceStore(db_path)
        self.profiles = ModelProfileStore(db_path)
        self.proactive_log = ProactiveLogStore(db_path)
        self._proactive_paused = False
        self.skills = SkillStore(db_path)
        self.stop = StopController(stop_state_path)
        self.loop = asyncio.new_event_loop()
        self._lock = threading.Lock()
        self._paused = False
        self._running_jobs = 0
        self._workers: set[ProcessWorker] = set()
        self._job_tasks: set[asyncio.Task[None]] = set()
        self._chat_futures: set[Any] = set()
        self._chats: dict[str, ChatSession] = {}
        self._running_chats = 0
        self._worker_sem: asyncio.Semaphore | None = None
        self._shutdown = threading.Event()
        self._started = time.monotonic()
        self._service: ResidentService | None = None
        self._awake = StayAwake()
        self._notifier = Notifier(self._on_notification)
        self._safety_note = "backup not configured"
        self.safety_level = self._compute_safety_level()
        self.registry: CapabilityRegistry = default_registry(self.safety_level)
        self.verifiers: dict[str, Verifier] = cast(
            "dict[str, Verifier]", verifiers_base.default_registry()
        )
        self.snapshots = SnapshotStore(db_path)
        self.gateway = ActionGateway(
            self.registry.specs(),
            persist_intent=self._persist_action,
            persist_dispatched=self._persist_action,
            persist_outcome=self._persist_action,
            stop_flag=self._dispatch_blocked,
            snapshot_before=self._snapshot_before,
            runner=self._gateway_runner,
        )
        self.objective_runner = ObjectiveRunner(db_path, self.gateway, self.verifiers)
        self.task_engine = TaskEngine(
            db_path, self.gateway, self.verifiers, stop_check=self._dispatch_blocked
        )

    def _compute_safety_level(self) -> SafetyLevel:
        """L4/L5: a verified backup + restore drill before any write is possible."""
        backup = self.config.backup
        if not (backup.enabled and backup.directory):
            return SafetyLevel.STOP_SECURED_PIPE
        try:
            drill = ensure_restore_drill(self.db_path, Path(backup.directory))
        except Exception as exc:  # unwritable backup dir etc: run, but no writes
            self._safety_note = f"backup/restore drill failed: {exc}"
            return SafetyLevel.UNREACHABLE_BACKUP
        self._safety_note = drill.detail or "restore drill passed"
        # With the drill passed, this build's ladder reaches L7: shell and
        # build/test execution exist with timeouts, bounded output and
        # process-tree cleanup (Phase 5).
        return SafetyLevel.SHELL_BUILD_TEST if drill.passed else SafetyLevel.UNREACHABLE_BACKUP

    # ── control plane (thread-safe; called from the pipe thread) ──────
    def status(self) -> dict[str, Any]:
        with self._lock:
            paused = self._paused
            running = self._running_jobs
        return {
            "op": "status",
            "ok": True,
            "pid": os.getpid(),
            "pipe_name": self.pipe_name,
            "sqlite_version": sqlite3.sqlite_version,
            "schema_version": get_schema_version(self.db_path),
            "stopped": self.stop.is_stopped(),
            "paused": paused,
            "pending_jobs": self.scheduler.pending_count(),
            "running_jobs": running,
            "running_chats": self._running_chats,
            "last_event_seq": self.journal.last_seq(),
            "uptime_s": round(time.monotonic() - self._started, 1),
            "stay_awake": self._awake.is_active,
            "safety_level": int(self.safety_level),
            "safety_note": self._safety_note,
        }

    def health(self) -> dict[str, Any]:
        status = self.status()
        keys = (
            "pid",
            "sqlite_version",
            "schema_version",
            "stopped",
            "paused",
            "pending_jobs",
            "running_jobs",
            "running_chats",
            "last_event_seq",
            "uptime_s",
            "stay_awake",
        )
        model_health = None
        if self.model is not None:
            probe = self.model.health()
            model_health = {
                "healthy": probe.healthy,
                "model_loaded": probe.model_loaded,
                "device": probe.device,
                "error": probe.error,
            }
        return {
            "op": "health",
            "ok": True,
            "sqlite_ok": True,  # bootstrap asserted the floor before serving
            "loop_alive": not self._shutdown.is_set(),
            "model": model_health,
            **{key: status[key] for key in keys},
        }

    def pause(self, reason: str = "user") -> dict[str, Any]:
        with self._lock:
            already = self._paused
            self._paused = True
        if not already:
            self._emit("RuntimePaused", {"reason": reason})
        return {"op": "pause", "ok": True, "paused": True, "reason": reason}

    def resume(self) -> dict[str, Any]:
        with self._lock:
            self._paused = False
        self.stop.clear()  # explicit user action is the only way out of stopped
        self._emit("RuntimeResumed", {})
        return {"op": "resume", "ok": True, "paused": False, "stopped": False}

    def stop_all(self) -> dict[str, Any]:
        state = self.stop.stop()
        with self._lock:
            self._paused = True
            workers = list(self._workers)
            chats = list(self._chat_futures)
        for worker in workers:
            worker.cancel()
        for chat in chats:
            chat.cancel()
        self._emit(
            "StopRequested", {"cancelled_workers": len(workers), "cancelled_chats": len(chats)}
        )
        return {
            "op": "stop",
            "ok": True,
            "stopped": True,
            "cancelled_workers": len(workers),
            "cancelled_chats": len(chats),
            "state": state,
        }

    def shutdown(self) -> dict[str, Any]:
        self._emit("RuntimeShutdownRequested", {})
        with self._lock:
            chats = list(self._chat_futures)
        for chat in chats:
            chat.cancel()
        self._shutdown.set()
        return {"op": "shutdown", "ok": True}

    def list_conversations(self, limit: int = 50) -> dict[str, Any]:
        items = self.conversations.list_conversations(limit=limit)
        return {
            "op": "conversations",
            "ok": True,
            "conversations": [
                {"id": c.id, "title": c.title, "updated_at": c.updated_at} for c in items
            ],
        }

    def conversation_messages(self, conversation_id: str, limit: int = 500) -> dict[str, Any]:
        conversation = self.conversations.get(conversation_id)
        if conversation is None:
            return {"op": "conversation", "ok": False, "error": "not_found"}
        messages = self.conversations.messages(conversation_id, limit)
        return {
            "op": "conversation",
            "ok": True,
            "conversation": {"id": conversation.id, "title": conversation.title},
            "messages": [
                {"role": m.role, "content": m.content, "created_at": m.created_at} for m in messages
            ],
        }

    def memory_op(self, action: str, fields: dict[str, Any]) -> dict[str, Any]:
        """Memory operations (Phase 6): provenance-preserving CRUD + FTS5 search."""
        try:
            if action == "add":
                result = self.memory_service.remember(
                    str(fields.get("content", "")),
                    MemoryKind(str(fields.get("kind", "semantic"))),
                    SourceLabel(str(fields.get("source", "user"))),
                    float(fields.get("confidence", 1.0)),
                    fields.get("scope"),
                )
                return {
                    "op": "memory",
                    "ok": True,
                    "action": action,
                    "entry": asdict(result["entry"]),
                    "contradictions": result["contradictions"],
                    "duplicates": result["duplicates"],
                }
            if action == "search":
                hits = self.memories.search(
                    str(fields.get("query", "")), int(fields.get("limit", 20))
                )
                return {
                    "op": "memory",
                    "ok": True,
                    "action": action,
                    "hits": [{"entry": asdict(h.entry), "rank": h.rank} for h in hits],
                }
            if action == "list":
                kind = fields.get("kind")
                entries = self.memories.list_all(
                    MemoryKind(str(kind)) if kind else None,
                    fields.get("scope"),
                    int(fields.get("limit", 100)),
                )
                return {
                    "op": "memory",
                    "ok": True,
                    "action": action,
                    "entries": [asdict(e) for e in entries],
                }
            if action == "confirm":
                entry = self.memories.confirm(str(fields["id"]), user=True)
                return {"op": "memory", "ok": True, "action": action, "entry": asdict(entry)}
            if action == "correct":
                entry = self.memories.correct(str(fields["id"]), str(fields["content"]))
                return {"op": "memory", "ok": True, "action": action, "entry": asdict(entry)}
            if action == "delete":
                deleted = self.memories.delete(str(fields["id"]))
                return {"op": "memory", "ok": True, "action": action, "deleted": deleted}
            if action == "export":
                return {
                    "op": "memory",
                    "ok": True,
                    "action": action,
                    "records": self.memories.export(),
                }
            if action == "retention":
                removed = self.memories.apply_retention(int(fields.get("keep_days", 90)))
                return {"op": "memory", "ok": True, "action": action, "removed": removed}
            if action == "contradictions":
                return {
                    "op": "memory",
                    "ok": True,
                    "action": action,
                    "entries": [asdict(e) for e in self.memories.contradictions()],
                }
        except (ValueError, KeyError, PermissionError, OSError) as exc:
            return {"op": "memory", "ok": False, "action": action, "error": str(exc)}
        return {"op": "memory", "ok": False, "action": action, "error": "unknown action"}

    def models_op(self, action: str, fields: dict[str, Any]) -> dict[str, Any]:
        """Adaptive models/resources (Phase 7): profiles, routing, resources."""
        try:
            if action == "profile_upsert":
                profile = ModelProfile(
                    id=str(fields["model_id"]),
                    task_kind=str(fields.get("task_kind", "")),
                    digest=str(fields.get("digest", "")),
                    provider=str(fields.get("provider", "ollama")),
                    num_ctx=int(fields.get("num_ctx", self.config.model.num_ctx)),
                    warm_tokens_per_sec=float(fields.get("warm_tokens_per_sec", 0.0)),
                    first_token_ms=float(fields.get("first_token_ms", 0.0)),
                    peak_vram_mb=int(fields.get("peak_vram_mb", 0)),
                    cold_start_s=float(fields.get("cold_start_s", 0.0)),
                    tool_call_valid_rate=float(fields.get("tool_call_valid_rate", 0.0)),
                    correct_capability_rate=float(fields.get("correct_capability_rate", 0.0)),
                )
                saved = self.profiles.upsert(profile)
                return {"op": "models", "ok": True, "action": action, "profile": asdict(saved)}
            if action in ("profiles", "list"):
                return {
                    "op": "models",
                    "ok": True,
                    "action": action,
                    "profiles": [
                        asdict(p) for p in self.profiles.list_profiles(fields.get("task_kind"))
                    ],
                }
            if action == "route":
                router = ModelRouter(
                    self.profiles.list_profiles(),
                    RoutingPolicy(primary_model=self.config.model.name),
                )
                decision = router.route(str(fields.get("task_kind", "")))
                decision_id = self.profiles.record_decision(decision)
                return {
                    "op": "models",
                    "ok": True,
                    "action": action,
                    "decision_id": decision_id,
                    "decision": asdict(decision),
                }
            if action == "decisions":
                return {
                    "op": "models",
                    "ok": True,
                    "action": action,
                    "decisions": [
                        asdict(d)
                        for d in self.profiles.recent_decisions(int(fields.get("limit", 20)))
                    ],
                }
            if action == "resources":
                from orion.infrastructure.model.vram import free_vram_mb

                governor = ResourceGovernor(
                    vram_probe=lambda: free_vram_mb(self.config.model.gpu_uuid)
                )
                state = governor.evaluate(
                    int(fields.get("required_vram_mb", 3000)), self.config.model.num_ctx
                )
                return {
                    "op": "models",
                    "ok": True,
                    "action": action,
                    "resources": {
                        "mode": state.mode.value,
                        "num_ctx": state.num_ctx,
                        "free_vram_mb": state.free_vram_mb,
                        "reason": state.reason,
                        "idle": ActivityTracker().is_idle(),
                    },
                }
        except (ValueError, KeyError, OSError) as exc:
            return {"op": "models", "ok": False, "action": action, "error": str(exc)}
        return {"op": "models", "ok": False, "action": action, "error": "unknown action"}

    def document_op(self, action: str, fields: dict[str, Any]) -> dict[str, Any]:
        try:
            if action == "index":
                record = self.documents.index_file(Path(str(fields["path"])))
                return {"op": "document", "ok": True, "action": action, "document": asdict(record)}
            if action == "search":
                hits = self.documents.search(
                    str(fields.get("query", "")), int(fields.get("limit", 20))
                )
                return {
                    "op": "document",
                    "ok": True,
                    "action": action,
                    "hits": [{"document": asdict(h.document), "rank": h.rank} for h in hits],
                }
            if action == "list":
                return {
                    "op": "document",
                    "ok": True,
                    "action": action,
                    "documents": [
                        asdict(d)
                        for d in self.documents.list_documents(int(fields.get("limit", 100)))
                    ],
                }
            if action == "delete":
                deleted = self.documents.delete(str(fields["id"]))
                return {"op": "document", "ok": True, "action": action, "deleted": deleted}
        except (ValueError, KeyError, OSError) as exc:
            return {"op": "document", "ok": False, "action": action, "error": str(exc)}
        return {"op": "document", "ok": False, "action": action, "error": "unknown action"}

    def experience_op(self, action: str, fields: dict[str, Any]) -> dict[str, Any]:
        if action in ("list", "recent"):
            limit = int(fields.get("limit", 20))
            entries = (
                self.experiences.for_task(str(fields["task_id"]))
                if fields.get("task_id")
                else self.experiences.recent(limit)
            )
            return {
                "op": "experience",
                "ok": True,
                "action": action,
                "experiences": [asdict(e) for e in entries],
            }
        return {"op": "experience", "ok": False, "action": action, "error": "unknown action"}

    def skill_op(self, action: str, fields: dict[str, Any]) -> dict[str, Any]:
        try:
            if action == "save":
                saved = self.skills.save(
                    str(fields["name"]), str(fields["content"]), str(fields.get("note", ""))
                )
                return {"op": "skill", "ok": True, "action": action, **asdict(saved)}
            if action == "versions":
                versions = self.skills.versions(str(fields["name"]))
                return {
                    "op": "skill",
                    "ok": True,
                    "action": action,
                    "versions": [asdict(v) for v in versions],
                }
            if action == "rollback":
                rolled = self.skills.rollback(str(fields["name"]), int(fields["version"]))
                return {"op": "skill", "ok": True, "action": action, **asdict(rolled)}
        except (ValueError, KeyError, OSError) as exc:
            return {"op": "skill", "ok": False, "action": action, "error": str(exc)}
        return {"op": "skill", "ok": False, "action": action, "error": "unknown action"}

    def proactive_policy(self) -> ProactivePolicy:
        section = self.config.proactive
        quiet = (
            QuietHours(section.quiet_hours_start, section.quiet_hours_end)
            if section.quiet_hours_start and section.quiet_hours_end
            else None
        )
        return ProactivePolicy(
            enabled=section.enabled,
            categories=frozenset(section.categories),
            max_per_hour=section.max_per_hour,
            max_per_day=section.max_per_day,
            dedup_window_s=section.dedup_window_s,
            quiet_hours=quiet,
        )

    def proactive_op(self, action: str, fields: dict[str, Any]) -> dict[str, Any]:
        """Proactive initiatives (Phase 8): opt-in, budgeted, one global pause."""
        if action == "pause":
            with self._lock:
                self._proactive_paused = True
            return {"op": "proactive", "ok": True, "action": action, "paused": True}
        if action == "resume":
            with self._lock:
                self._proactive_paused = False
            return {"op": "proactive", "ok": True, "action": action, "paused": False}
        if action == "status":
            with self._lock:
                paused = self._proactive_paused
            policy = self.proactive_policy()
            return {
                "op": "proactive",
                "ok": True,
                "action": action,
                "enabled": policy.enabled,
                "paused": paused,
                "categories": sorted(policy.categories),
                "recent_initiatives": len(self.proactive_log.recent()),
            }
        if action == "propose":
            with self._lock:
                paused = self._proactive_paused
            if paused:
                return {
                    "op": "proactive",
                    "ok": True,
                    "allowed": False,
                    "reason": "globally paused",
                }
            if self._dispatch_blocked():
                return {
                    "op": "proactive",
                    "ok": True,
                    "allowed": False,
                    "reason": "stopped or paused",
                }
            initiative = Initiative(
                category=str(fields.get("category", "")),
                subject=str(fields.get("subject", "")),
                title=str(fields.get("title", "")),
                fingerprint=str(fields.get("fingerprint", "")),
            )
            governor = ProactiveGovernor(
                self.proactive_policy(), history=self.proactive_log.recent()
            )
            decision = governor.evaluate(initiative)
            if not decision.allowed:
                return {"op": "proactive", "ok": True, "allowed": False, "reason": decision.reason}
            record = governor.record(initiative)
            initiative_id = self.proactive_log.record(
                initiative.category, initiative.subject, initiative.title, record.fingerprint
            )
            self._notifier.send(
                Notification(
                    NOTIFY_NEEDS_YOU,
                    title=initiative.title or "Orion has a suggestion",
                    body=initiative.subject,
                )
            )
            return {
                "op": "proactive",
                "ok": True,
                "allowed": True,
                "id": initiative_id,
                "reason": decision.reason,
            }
        return {"op": "proactive", "ok": False, "action": action, "error": "unknown action"}

    def notes_list(self, aggregate_id: str) -> dict[str, Any]:
        notes = self.project_notes.list_for(aggregate_id)
        return {"op": "notes", "ok": True, "notes": [asdict(note) for note in notes]}

    def notes_add(self, content: str, aggregate_id: str | None = None) -> dict[str, Any]:
        if not content.strip():
            return {"op": "note", "ok": False, "error": "empty note"}
        note = self.project_notes.add(content, aggregate_id)
        return {"op": "note", "ok": True, "note": asdict(note)}

    def events_since(self, seq: int, limit: int) -> dict[str, Any]:
        return {
            "op": "events",
            "ok": True,
            "events": self.journal.since(seq, limit),
            "last_seq": self.journal.last_seq(),
        }

    def notify(
        self,
        kind: str,
        title: str = "",
        body: str = "",
        objective_id: str | None = None,
    ) -> dict[str, Any]:
        """Raise one of the 3 notification kinds (resident-side, UI-independent)."""
        try:
            notification = Notification(kind, objective_id=objective_id, title=title, body=body)
        except ValueError as exc:
            return {"op": "notify", "ok": False, "error": str(exc)}
        self._notifier.send(notification)
        return {"op": "notify", "ok": True, "kind": kind}

    def _on_notification(self, notification: Notification) -> None:
        self._emit(
            "Notification",
            notification.to_payload(),
            notification_kind=notification.kind,
            user_visible=True,
        )

    # ── chat (Phase 2) ────────────────────────────────────────────────
    # The pipe is a synchronous handle, so reads and writes on one
    # connection must never be pending at the same time. Chat is therefore
    # a session: chat_start returns immediately, the client polls
    # chat_poll for incremental chunks, and cancel is a plain op.
    def start_chat(self, message: dict[str, Any], request_id: str) -> dict[str, Any]:
        with self._lock:
            if request_id in self._chats:
                return {"op": "chat_start", "ok": False, "error": "duplicate request_id"}
            session = ChatSession(request_id=request_id)
            self._chats[request_id] = session
        future = asyncio.run_coroutine_threadsafe(self._chat(session, message), self.loop)
        with self._lock:
            self._chat_futures.add(future)
            self._running_chats += 1
        future.add_done_callback(self._chat_finished)
        return {"op": "chat_start", "ok": True, "request_id": request_id}

    def _chat_finished(self, future: Any) -> None:
        with self._lock:
            self._chat_futures.discard(future)
            self._running_chats -= 1

    def poll_chat(self, request_id: str, cursor: int = 0) -> dict[str, Any]:
        with self._lock:
            session = self._chats.get(request_id)
            if session is None:
                return {"op": "chat_poll", "ok": False, "error": "unknown request_id"}
            chunks = session.chunks[cursor:]
            next_cursor = cursor + len(chunks)
            response = {
                "op": "chat_poll",
                "ok": True,
                "request_id": request_id,
                "chunks": chunks,
                "cursor": next_cursor,
                "state": session.state,
                "conversation_id": session.conversation_id,
                "error": session.error,
                "usage": session.usage,
                "finish_reason": session.finish_reason,
            }
            if session.state != "running" and next_cursor >= len(session.chunks):
                del self._chats[request_id]  # final poll consumed
            return response

    def cancel_chat(self, request_id: str) -> dict[str, Any]:
        with self._lock:
            session = self._chats.get(request_id)
        if session is None:
            return {"op": "cancel", "ok": False, "error": "unknown request_id"}
        session.cancel.set()
        return {"op": "cancel", "ok": True, "request_id": request_id}

    async def _chat(self, session: ChatSession, message: dict[str, Any]) -> None:
        try:
            await self._chat_turn(session, message)
        except asyncio.CancelledError:
            self._persist_interrupted(session)
            self._finish(session, "cancelled")
            raise
        except Exception as exc:
            self._finish(session, "error", error=str(exc))

    def _finish(self, session: ChatSession, state: str, error: str | None = None) -> None:
        with self._lock:
            if session.state == "running":
                session.state = state
                if error is not None:
                    session.error = error

    def _persist_interrupted(self, session: ChatSession) -> None:
        conversation_id = session.conversation_id
        if conversation_id is None:
            return
        with self._lock:
            partial = "".join(session.chunks)
        with suppress(Exception):  # shutdown path must never raise
            self.conversations.append_message(
                conversation_id, "assistant", partial + " [cancelled]", source="host"
            )

    async def _chat_turn(self, session: ChatSession, message: dict[str, Any]) -> None:
        user_text = str(message.get("message", ""))
        if not user_text.strip():
            self._finish(session, "error", error="empty message")
            return
        with self._lock:
            paused = self._paused
        if paused or self.stop.is_stopped():
            self._finish(session, "error", error="resident is paused or stopped")
            return
        if self.model is None:
            self._finish(session, "error", error="no model provider configured")
            return

        conversation_id = message.get("conversation_id")
        conversation = self.conversations.get(str(conversation_id)) if conversation_id else None
        if conversation is None:
            conversation = self.conversations.create(
                title=user_text.strip()[:60], model_id=self.config.model.name
            )
        with self._lock:
            session.conversation_id = conversation.id
        self.conversations.append_message(conversation.id, "user", user_text, source="user")
        stored = self.conversations.messages(conversation.id)
        history = [
            HistoryTurn(role=m.role, content=m.content, source=SourceLabel.USER)
            for m in stored[:-1]
        ]

        budget = ContextBudget.for_context(self.config.model.num_ctx)
        request = build_request(
            request_id=session.request_id,
            model_id=self.config.model.name,
            system_prompt=CHAT_SYSTEM_PROMPT,
            history=history,
            user_message=user_text,
            budget=budget,
            num_ctx=self.config.model.num_ctx,
            temperature=self.config.model.temperature,
        )

        failed: str | None = None
        async for chunk in self.model.generate(request):
            if session.cancel.is_set():
                await self.model.cancel(session.request_id)
                break
            if chunk.kind == "delta":
                with self._lock:
                    session.chunks.append(chunk.text)
            elif chunk.kind == "tool_call":
                with self._lock:
                    session.tool_calls.append(chunk.tool_call or {})
            elif chunk.kind == "usage":
                with self._lock:
                    session.usage = {
                        "prompt_tokens": chunk.prompt_tokens,
                        "completion_tokens": chunk.completion_tokens,
                    }
            elif chunk.kind == "done":
                session.finish_reason = chunk.finish_reason or "stop"
            elif chunk.kind == "error":
                failed = chunk.text or "model error"

        with self._lock:
            reply = "".join(session.chunks)
        if failed is not None:
            self._finish(session, "error", error=failed)
            return
        if session.cancel.is_set():
            self.conversations.append_message(
                conversation.id, "assistant", reply + " [cancelled]", source="host"
            )
            self._finish(session, "cancelled")
            return
        self.conversations.append_message(
            conversation.id,
            "assistant",
            reply,
            source="host",
            tokens=session.usage.get("completion_tokens"),
        )
        self._finish(session, "done")

    def recover_actions(self) -> list[str]:
        """A persisted DISPATCHED action after a crash is UNKNOWN (ROADMAP §4.7).

        The outcome cannot be assumed: mark UNKNOWN, persist, and record it.
        Reconciliation (capability-specific inspection) resolves it later;
        nothing resumes silently.
        """
        from orion.infrastructure.persistence.sqlite.uow import UnitOfWork
        from orion.shared.enums import ActionStatus

        unknown: list[str] = []
        with UnitOfWork(self.db_path) as uow, uow.transaction():
            for record in uow.list_actions_by_status(ActionStatus.DISPATCHED.value):
                record.mark_unknown()
                uow.write_action(record)
                uow.write_events(
                    [
                        DomainEvent(
                            aggregate_type="action",
                            aggregate_id=record.id,
                            event_type="ActionMarkedUnknown",
                            payload={
                                "action_id": record.id,
                                "capability_id": (
                                    record.intent.capability_id if record.intent else None
                                ),
                                "job_id": record.intent.job_id if record.intent else None,
                            },
                            source=SourceLabel.HOST,
                            created_at=_now_iso(),
                            user_visible=True,
                        )
                    ]
                )
                unknown.append(record.id)
        return unknown

    def _emit(
        self,
        event_type: str,
        payload: dict[str, Any],
        *,
        notification_kind: str | None = None,
        user_visible: bool | None = None,
    ) -> int:
        visible = (
            event_type in {"StopRequested", "RuntimeStarted"}
            if user_visible is None
            else user_visible
        )
        return append_event(
            self.db_path,
            DomainEvent(
                aggregate_type="runtime",
                aggregate_id="resident",
                event_type=event_type,
                payload=payload,
                source=SourceLabel.HOST,
                created_at=_now_iso(),
                user_visible=visible,
                notification_kind=notification_kind,
            ),
        )

    # ── loop ──────────────────────────────────────────────────────────
    def run(self) -> None:
        """Blocking: run the resident until shutdown."""
        asyncio.set_event_loop(self.loop)
        try:
            self.loop.run_until_complete(self.serve())
        finally:
            self.loop.close()

    async def serve(self) -> None:
        self._worker_sem = asyncio.Semaphore(self.config.resources.max_workers)
        interrupted = self.scheduler.recover_interrupted()
        unknown_actions = self.recover_actions()
        self._emit(
            "RuntimeStarted",
            {
                "interrupted_jobs": interrupted,
                "unknown_actions": unknown_actions,
                "pid": os.getpid(),
                "pipe": self.pipe_name,
            },
        )
        self._service = ResidentService(self, self.pipe_name, self.install_key)
        pipe_thread = threading.Thread(
            target=self._service.serve_forever, name="orion-pipe", daemon=True
        )
        pipe_thread.start()
        ticker = asyncio.create_task(self._tick())
        try:
            await asyncio.to_thread(self._shutdown.wait)
        finally:
            ticker.cancel()
            with suppress(asyncio.CancelledError):
                await ticker
            await self._drain_jobs()
            self._unblock_pipe()
            pipe_thread.join(timeout=5)
            self._emit("RuntimeStopped", {})

    async def _tick(self) -> None:
        delay = TICK_SECONDS
        while True:
            try:
                worked = await self._process_due()
            except Exception as exc:  # the resident must survive any single tick
                print(f"resident tick error: {exc}", file=sys.stderr, flush=True)
                worked = False
            # Back off while idle so the resident stays <1% CPU; any work
            # resets to the fast tick.
            delay = TICK_SECONDS if worked else min(delay * 2, MAX_IDLE_TICK_SECONDS)
            await asyncio.sleep(delay)

    async def _process_due(self) -> bool:
        """Claim and start due jobs. Returns True when there was work."""
        with self._lock:
            if self._paused:
                return False
        if self.stop.is_stopped():
            return False
        if is_low_battery():
            # Pause + checkpoint on low battery instead of draining it.
            self.pause("low_battery")
            return True
        jobs = await asyncio.to_thread(self.scheduler.due, time.time(), 10)
        for job in jobs:
            task = asyncio.create_task(self._run_job(job))
            self._job_tasks.add(task)
            task.add_done_callback(self._job_tasks.discard)
        return bool(jobs)

    async def _run_job(self, job: ScheduledJobRecord) -> None:
        assert self._worker_sem is not None
        with self._lock:
            self._running_jobs += 1
            first = self._running_jobs == 1
        if first:
            self._awake.request()  # keep the system awake only while work runs
        try:
            async with self._worker_sem:
                if job.job_type == "run_capability":
                    result = await asyncio.to_thread(self._execute_capability, job)
                elif job.job_type == "noop":
                    result = WorkerResult(success=True, parsed={"success": True})
                elif job.job_type == "proactive_proposal":
                    # A monitor firing on schedule: the same opt-in/budget/dedup
                    # policy as user-facing proposals decides whether it acts.
                    proposal = self.proactive_op("propose", job.payload)
                    result = WorkerResult(success=True, parsed=proposal)
                else:
                    result = WorkerResult(success=False, error=f"unknown job type {job.job_type!r}")
            if result.success:
                self.scheduler.complete(job.id, self._job_event(job, "JobSucceeded", result))
                self._notifier.send(
                    Notification(NOTIFY_DONE, title=f"Finished: {job.job_type}", body=job.id)
                )
            else:
                failure = result.crash or result.error or "worker failed"
                self.scheduler.fail(job.id, failure, self._job_event(job, "JobFailed", result))
                self._notifier.send(
                    Notification(NOTIFY_STUCK, title=f"Stuck: {job.job_type}", body=failure)
                )
        finally:
            with self._lock:
                self._running_jobs -= 1
                last = self._running_jobs == 0
            if last:
                self._awake.release()  # awake is always released

    def _dispatch_blocked(self) -> bool:
        with self._lock:
            paused = self._paused
        return paused or self.stop.is_stopped()

    def _persist_action(self, record: ActionRecord) -> None:
        """RULE-A audit: the action record and its event commit together."""
        intent = record.intent
        with UnitOfWork(self.db_path) as uow, uow.transaction():
            uow.write_action(record)
            uow.write_events(
                [
                    DomainEvent(
                        aggregate_type="action",
                        aggregate_id=record.id,
                        event_type="ActionRecorded",
                        payload={
                            "action_id": record.id,
                            "task_id": record.task_id,
                            "capability_id": intent.capability_id if intent else None,
                            "status": record.status.value,
                            "args_hash": intent.args_hash if intent else None,
                            "target": intent.target if intent else None,
                            "evidence": asdict(record.evidence) if record.evidence else None,
                        },
                        source=SourceLabel.HOST,
                        created_at=_now_iso(),
                        user_visible=True,
                    )
                ]
            )

    def _snapshot_before(self, path: Path, preimage: str) -> str:
        if not path.exists():
            return ""  # creating a new file: undo removes it instead of restoring
        return self.snapshots.snapshot_file(path)

    def _gateway_runner(
        self, entrypoint: str, args: dict[str, Any], limits: Limits | None = None
    ) -> WorkerResult:
        return self._run_worker(entrypoint, args, limits)

    def _run_worker(
        self, entrypoint: str, args: dict[str, Any], limits: Limits | None = None
    ) -> WorkerResult:
        worker = ProcessWorker(
            limits or Limits(),
            memory_limit_mb=self.config.resources.worker_memory_limit_mb,
            module_root=self.worker_module_root,
        )
        with self._lock:
            self._workers.add(worker)
        try:
            return worker.run(entrypoint, args)
        finally:
            with self._lock:
                self._workers.discard(worker)

    def _execute_capability(self, job: ScheduledJobRecord) -> WorkerResult:
        payload = job.payload
        capability_id = payload.get("capability_id")
        if isinstance(capability_id, str) and capability_id:
            args = dict(payload.get("args") or {})
            target = args.get("path") if isinstance(args.get("path"), str) else None
            dispatch = self.gateway.dispatch(
                str(payload.get("task_id", "")),
                capability_id,
                args,
                target=target,
                job_id=job.id,
            )
            return WorkerResult(
                success=dispatch.success,
                exit_code=(
                    dispatch.evidence.exit_code
                    if dispatch.evidence and dispatch.evidence.exit_code is not None
                    else 0
                ),
                parsed={
                    "status": dispatch.status.value,
                    "action_id": dispatch.record_id,
                    "output": dispatch.output,
                },
                crash=None if dispatch.success else f"action {dispatch.status.value}",
            )
        # Raw worker path: tests/internal plumbing only, never a capability
        # dispatch (capabilities go through the gateway above).
        entrypoint = payload.get("entrypoint")
        if not isinstance(entrypoint, str) or not entrypoint:
            return WorkerResult(success=False, error="payload missing entrypoint")
        limits = Limits(timeout_ms=int(payload.get("timeout_ms", Limits().timeout_ms)))
        return self._run_worker(entrypoint, dict(payload.get("args", {})), limits)

    def start_objective(self, intent_text: str, workspace_path: str) -> dict[str, Any]:
        """Run the Phase 3 vertical slice: objective -> gateway -> verifier."""
        try:
            outcome = self.objective_runner.run(intent_text, workspace_path)
        except (ValueError, KeyError, RuntimeError) as exc:
            return {"op": "objective", "ok": False, "error": str(exc)}
        return {"op": "objective", "ok": True, **outcome.to_dict()}

    def run_objective(
        self,
        intent_text: str,
        workspace_path: str,
        steps: list[dict[str, Any]] | None = None,
        budgets: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Multi-step objective through the task engine (unattended)."""
        try:
            specs = (
                [
                    StepSpec(
                        title=str(raw["title"]),
                        capability_id=str(raw["capability_id"]),
                        args=dict(raw.get("args") or {}),
                        verifier_id=raw.get("verifier_id"),
                        depends_on=tuple(int(i) for i in raw.get("depends_on", ())),
                    )
                    for raw in steps
                ]
                if steps
                else [
                    StepSpec(
                        "Inspect workspace",
                        "workspace.inspect",
                        {"path": workspace_path},
                        "file_list_counts",
                    )
                ]
            )
            report = self.task_engine.start(
                intent_text,
                workspace_path,
                specs,
                Budgets(**budgets) if budgets else None,
            )
        except (ValueError, KeyError, RuntimeError, TypeError) as exc:
            return {"op": "objective_run", "ok": False, "error": str(exc)}
        return {"op": "objective_run", "ok": True, **asdict(report)}

    def _job_event(
        self, job: ScheduledJobRecord, event_type: str, result: WorkerResult
    ) -> DomainEvent:
        return DomainEvent(
            aggregate_type="job",
            aggregate_id=job.id,
            event_type=event_type,
            payload={
                "job_id": job.id,
                "job_type": job.job_type,
                "success": result.success,
                "crash": result.crash,
                "error": result.error,
                "duration_ms": result.duration_ms,
                "output": _summarize_output(result.parsed),
            },
            source=SourceLabel.HOST,
            created_at=_now_iso(),
            user_visible=True,
        )

    async def _drain_jobs(self) -> None:
        with self._lock:
            workers = list(self._workers)
            tasks = list(self._job_tasks)
        for worker in workers:
            worker.cancel()
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    def _unblock_pipe(self) -> None:
        """Connect-and-close so the pipe thread leaves accept() and sees shutdown."""
        try:
            with PipeClient(self.pipe_name).connect(1.0):
                pass
        except (OSError, PIPE_ERROR):
            pass


def _summarize_output(parsed: dict[str, Any] | None) -> dict[str, Any] | None:
    if parsed is None:
        return None
    output = parsed.get("output")
    if not isinstance(output, dict):
        return None
    rendered = json.dumps(output, separators=(",", ":"), sort_keys=True)
    if len(rendered) <= MAX_EVENT_OUTPUT_CHARS:
        return output
    counts = output.get("counts")
    return {
        "truncated": True,
        "output_chars": len(rendered),
        "counts": counts if isinstance(counts, dict) else None,
    }
