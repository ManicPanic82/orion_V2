"""Resident pipe service.

Serves request/response over the DACL-protected named pipe:

1. Handshake (nonce + HMAC proof both ways, keyed by the per-install key
   in ``%LOCALAPPDATA%\\Orion\\install.key``) so only our own binaries can
   drive the resident.
2. Ops dispatched to a control plane: ``ping``, ``status``, ``health``,
   ``pause``, ``resume``, ``stop``, ``events`` (resync by seq), ``notify``,
   ``conversations``, ``conversation``, ``chat_start``, ``chat_poll``,
   ``cancel`` and ``shutdown``.

Chat is poll-based on purpose: a synchronous pipe handle must never have a
pending read and a pending write at the same time, so the resident never
streams server-push frames. The client starts a turn, polls for chunks and
can cancel at any poll boundary.

The UI is unelevated and never opens SQLite; it only sends requests here.
The real control plane is :class:`orion.resident.runtime.ResidentRuntime`;
tests provide their own.
"""

from __future__ import annotations

import uuid
from typing import Any, Protocol

from orion.infrastructure.ipc import handshake
from orion.infrastructure.ipc.pipe import DEFAULT_PIPE_NAME, PIPE_ERROR, PipeServer
from orion.infrastructure.ipc.session import BUILD
from orion.shared.version import PROTOCOL_VERSION


class ResidentControl(Protocol):
    """Thread-safe surface the pipe thread may call."""

    def status(self) -> dict[str, Any]: ...

    def health(self) -> dict[str, Any]: ...

    def pause(self) -> dict[str, Any]: ...

    def resume(self) -> dict[str, Any]: ...

    def stop_all(self) -> dict[str, Any]: ...

    def shutdown(self) -> dict[str, Any]: ...

    def events_since(self, seq: int, limit: int) -> dict[str, Any]: ...

    def memory_op(self, action: str, fields: dict[str, Any]) -> dict[str, Any]: ...

    def skill_op(self, action: str, fields: dict[str, Any]) -> dict[str, Any]: ...

    def document_op(self, action: str, fields: dict[str, Any]) -> dict[str, Any]: ...

    def models_op(self, action: str, fields: dict[str, Any]) -> dict[str, Any]: ...

    def proactive_op(self, action: str, fields: dict[str, Any]) -> dict[str, Any]: ...

    def experience_op(self, action: str, fields: dict[str, Any]) -> dict[str, Any]: ...

    def notes_list(self, aggregate_id: str) -> dict[str, Any]: ...

    def notes_add(self, content: str, aggregate_id: str | None = None) -> dict[str, Any]: ...

    def notify(
        self,
        kind: str,
        title: str = "",
        body: str = "",
        objective_id: str | None = None,
    ) -> dict[str, Any]: ...

    def list_conversations(self, limit: int = 50) -> dict[str, Any]: ...

    def conversation_messages(self, conversation_id: str, limit: int = 500) -> dict[str, Any]: ...

    def start_chat(self, message: dict[str, Any], request_id: str) -> dict[str, Any]: ...

    def poll_chat(self, request_id: str, cursor: int = 0) -> dict[str, Any]: ...

    def cancel_chat(self, request_id: str) -> dict[str, Any]: ...

    def start_objective(self, intent_text: str, workspace_path: str) -> dict[str, Any]: ...

    def run_objective(
        self,
        intent_text: str,
        workspace_path: str,
        steps: list[dict[str, Any]] | None = None,
        budgets: dict[str, Any] | None = None,
    ) -> dict[str, Any]: ...


class ResidentService:
    """Serves one client at a time over the resident pipe."""

    def __init__(
        self,
        control: ResidentControl,
        pipe_name: str = DEFAULT_PIPE_NAME,
        install_key: bytes | None = None,
    ) -> None:
        self.control = control
        self.pipe_name = pipe_name
        self.install_key = install_key
        self._shutdown = False

    # -- one client ------------------------------------------------------
    def _handle_client(self, conn: PipeServer) -> None:
        try:
            self._serve_client(conn)
        except PIPE_ERROR:
            return  # client closed the pipe mid-session

    def _serve_client(self, conn: PipeServer) -> None:
        key = self.install_key or handshake.get_or_create_install_key()
        request = conn.recv()
        if request.get("op") != "hello":
            conn.send({"op": "error", "code": "expected_hello"})
            return
        nonce = str(request.get("nonce", ""))
        server_nonce = handshake.new_nonce()
        conn.send(
            {
                "op": "hello_ack",
                "server_nonce": server_nonce,
                "server_build": BUILD,
                "v": PROTOCOL_VERSION,
                "proof": handshake.proof(nonce, key),
            }
        )
        proof_message = conn.recv()
        if proof_message.get("op") != "hello_proof" or not handshake.verify_proof(
            server_nonce, str(proof_message.get("proof", "")), key
        ):
            conn.send({"op": "error", "code": "peer_unverified"})
            return
        conn.send({"op": "hello_ok", "server_build": BUILD})

        try:
            while True:
                message = conn.recv()
                try:
                    response = self._dispatch(message)
                except Exception as exc:  # a control-plane bug must not hang the client
                    response = {"op": "error", "code": "dispatch_error", "detail": str(exc)}
                conn.send(response)
                if response.get("op") == "shutdown":
                    self._shutdown = True
                    return
        except PIPE_ERROR:
            return  # client closed the pipe

    def _dispatch(self, message: dict[str, Any]) -> dict[str, Any]:
        op = message.get("op")
        if op == "ping":
            return {"op": "ping", "ok": True}
        if op == "status":
            return self.control.status()
        if op == "health":
            return self.control.health()
        if op == "pause":
            return self.control.pause()
        if op == "resume":
            return self.control.resume()
        if op == "stop":
            return self.control.stop_all()
        if op == "shutdown":
            return self.control.shutdown()
        if op == "events":
            seq = int(message.get("seq", 0))
            limit = int(message.get("limit", 500))
            return self.control.events_since(seq, limit)
        if op == "notify":
            objective_id = message.get("objective_id")
            return self.control.notify(
                str(message.get("kind", "")),
                str(message.get("title", "")),
                str(message.get("body", "")),
                str(objective_id) if objective_id is not None else None,
            )
        if op == "conversations":
            return self.control.list_conversations(int(message.get("limit", 50)))
        if op == "conversation":
            return self.control.conversation_messages(
                str(message.get("id", "")), int(message.get("limit", 500))
            )
        if op == "chat_start":
            request_id = str(message.get("request_id") or uuid.uuid4().hex)
            return self.control.start_chat(message, request_id)
        if op == "chat_poll":
            return self.control.poll_chat(
                str(message.get("request_id", "")), int(message.get("cursor", 0))
            )
        if op == "cancel":
            return self.control.cancel_chat(str(message.get("request_id", "")))
        if op == "objective_start":
            return self.control.start_objective(
                str(message.get("intent", "")), str(message.get("workspace", ""))
            )
        if op == "memory":
            fields = {k: v for k, v in message.items() if k not in ("op", "action")}
            return self.control.memory_op(str(message.get("action", "")), fields)
        if op == "skill":
            fields = {k: v for k, v in message.items() if k not in ("op", "action")}
            return self.control.skill_op(str(message.get("action", "")), fields)
        if op == "document":
            fields = {k: v for k, v in message.items() if k not in ("op", "action")}
            return self.control.document_op(str(message.get("action", "")), fields)
        if op == "experience":
            fields = {k: v for k, v in message.items() if k not in ("op", "action")}
            return self.control.experience_op(str(message.get("action", "")), fields)
        if op == "models":
            fields = {k: v for k, v in message.items() if k not in ("op", "action")}
            return self.control.models_op(str(message.get("action", "")), fields)
        if op == "proactive":
            fields = {k: v for k, v in message.items() if k not in ("op", "action")}
            return self.control.proactive_op(str(message.get("action", "")), fields)
        if op == "notes_list":
            return self.control.notes_list(str(message.get("objective_id", "")))
        if op == "notes_add":
            aggregate = message.get("objective_id")
            return self.control.notes_add(
                str(message.get("content", "")),
                str(aggregate) if aggregate is not None else None,
            )
        if op == "objective_run":
            raw_steps = message.get("steps")
            raw_budgets = message.get("budgets")
            return self.control.run_objective(
                str(message.get("intent", "")),
                str(message.get("workspace", "")),
                list(raw_steps) if isinstance(raw_steps, list) else None,
                dict(raw_budgets) if isinstance(raw_budgets, dict) else None,
            )
        return {"op": "error", "code": "unknown_op", "detail": str(op)}

    # -- loop ------------------------------------------------------------
    def serve_forever(self) -> None:
        with PipeServer(self.pipe_name) as server:
            while not self._shutdown:
                server.accept()
                try:
                    self._handle_client(server)
                finally:
                    server.disconnect()

    def serve_once(self) -> None:
        """Serve exactly one client (tests and spike evidence)."""
        with PipeServer(self.pipe_name) as server:
            server.accept()
            try:
                self._handle_client(server)
            finally:
                server.disconnect()
