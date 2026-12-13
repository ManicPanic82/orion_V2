"""Resident pipe service.

Serves request/response over the DACL-protected named pipe:

1. Handshake (nonce + HMAC proof both ways, keyed by the per-install key
   in ``%LOCALAPPDATA%\\Orion\\install.key``) so only our own binaries can
   drive the resident.
2. Ops dispatched to a control plane: ``ping``, ``status``, ``health``,
   ``pause``, ``resume``, ``stop``, ``events`` (resync by seq) and
   ``shutdown``.

The UI is unelevated and never opens SQLite; it only sends requests here.
The real control plane is :class:`orion.resident.runtime.ResidentRuntime`;
tests provide their own.
"""

from __future__ import annotations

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

    def notify(
        self,
        kind: str,
        title: str = "",
        body: str = "",
        objective_id: str | None = None,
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
                response = self._dispatch(message)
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
