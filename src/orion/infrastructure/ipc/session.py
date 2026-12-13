"""Client session — connect + mutual nonce/HMAC handshake.

Lives in the IPC layer (not the resident) so the unelevated UI can drive the
resident without importing resident internals.
"""

from __future__ import annotations

from orion.infrastructure.ipc import handshake
from orion.infrastructure.ipc.pipe import DEFAULT_PIPE_NAME, PipeClient
from orion.shared.version import PROTOCOL_VERSION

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
