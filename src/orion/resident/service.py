"""Resident pipe service (Phase 0 Spike C).

Serves request/response over the DACL-protected named pipe:

1. Handshake (nonce + HMAC proof both ways, keyed by the per-install key
   in ``%LOCALAPPDATA%\\Orion\\install.key``) so only our own binaries can
   drive the resident.
2. Ops: ``ping``, ``status``, ``stop``, ``shutdown``.

The UI is unelevated and never opens SQLite; it only sends requests here.
The service is deliberately transport-thin: the resident main wires the
status provider after bootstrap, so this module can be tested without a
SQLite runtime at the floor.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pywintypes

from orion.infrastructure.ipc import handshake
from orion.infrastructure.ipc.pipe import DEFAULT_PIPE_NAME, PipeClient, PipeServer
from orion.shared.version import PROTOCOL_VERSION
from orion.supervisor.stop_controller import StopController

BUILD = f"orion-dev/1.0 proto{PROTOCOL_VERSION}"


def open_session(
    name: str = DEFAULT_PIPE_NAME, timeout_s: float = 5.0, install_key: bytes | None = None
) -> PipeClient:
    """Connect and complete the mutual nonce/HMAC handshake."""
    key = install_key or handshake.get_or_create_install_key()
    client = PipeClient(name).connect(timeout_s)
    nonce = handshake.new_nonce()
    client.send({"op": "hello", "nonce": nonce, "client_build": BUILD, "v": PROTOCOL_VERSION})
    ack = client.recv()
    if ack.get("op") != "hello_ack" or not handshake.verify_proof(
        nonce, str(ack.get("proof", "")), key
    ):
        client.close()
        raise RuntimeError("peer_unverified")
    client.send({"op": "hello_proof", "proof": handshake.proof(str(ack["server_nonce"]), key)})
    ok = client.recv()
    if ok.get("op") != "hello_ok":
        client.close()
        raise RuntimeError(f"handshake_rejected: {ok!r}")
    return client


class ResidentService:
    """Serves one client at a time over the resident pipe."""

    def __init__(
        self,
        status_provider: Callable[[], dict[str, Any]],
        stop_state_path: Path,
        pipe_name: str = DEFAULT_PIPE_NAME,
        install_key: bytes | None = None,
    ) -> None:
        self.status_provider = status_provider
        self.stop_state_path = stop_state_path
        self.pipe_name = pipe_name
        self.install_key = install_key
        self._shutdown = False

    # -- one client ------------------------------------------------------
    def _handle_client(self, conn: PipeServer) -> None:
        try:
            self._serve_client(conn)
        except pywintypes.error:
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
                op = message.get("op")
                if op == "ping":
                    conn.send({"op": "ping", "ok": True})
                elif op == "status":
                    conn.send(self.status_provider())
                elif op == "stop":
                    state = StopController(self.stop_state_path).stop()
                    conn.send({"op": "stop", "ok": True, "state": state})
                elif op == "shutdown":
                    conn.send({"op": "shutdown", "ok": True})
                    self._shutdown = True
                    return
                else:
                    conn.send({"op": "error", "code": "unknown_op", "detail": str(op)})
        except pywintypes.error:
            return  # client closed the pipe

    # -- loop ------------------------------------------------------------
    def serve_forever(self) -> None:
        with PipeServer(self.pipe_name) as server:
            while not self._shutdown:
                server.accept()
                try:
                    self._handle_client(server)
                except pywintypes.error:
                    pass  # client vanished; keep serving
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


def default_status_provider(db_path: Path, stop_state_path: Path) -> Callable[[], dict[str, Any]]:
    """Status payload for the UI: versions, stop state, pid. Read-only."""
    import sqlite3

    from orion.infrastructure.persistence.sqlite.migrations import get_schema_version
    from orion.resident.bootstrap import read_stop_state

    def status() -> dict[str, Any]:
        stop = read_stop_state(stop_state_path)
        return {
            "op": "status",
            "ok": True,
            "sqlite_version": sqlite3.sqlite_version,
            "schema_version": get_schema_version(db_path),
            "stopped": bool(stop.get("stopped", False)),
            "pid": os.getpid(),
            "build": BUILD,
        }

    return status
