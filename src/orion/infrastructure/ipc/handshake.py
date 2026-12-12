"""Handshake — version, PID/path identity, nonce proof.

Client → handshake {v, client_build, client_exe_hash, client_pid, nonce}
Server → handshake_ack {v, server_build, server_exe_hash, head_seq, accepted, server_nonce}
Client echoes server_nonce. Mismatch → error `peer_unverified` + close.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import uuid
from dataclasses import dataclass


@dataclass(frozen=True)
class HandshakeResult:
    accepted: bool
    server_build: str = ""
    server_exe_hash: str = ""
    head_seq: int = 0
    server_nonce: str = ""


def new_nonce() -> str:
    return uuid.uuid4().hex


def install_key_path() -> str:
    base = os.environ.get("LOCALAPPDATA", ".")
    return os.path.join(base, "Orion", "install.key")


def get_or_create_install_key() -> bytes:
    """Per-install HMAC key — restricts peer proof to our own binaries."""
    path = install_key_path()
    if os.path.exists(path):
        with open(path, "rb") as f:
            return f.read().strip()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    key = uuid.uuid4().bytes
    with open(path, "wb") as f:
        f.write(key.hex().encode())
    return key


def proof(nonce: str, key: bytes) -> str:
    return hmac.new(key, nonce.encode("utf-8"), hashlib.sha256).hexdigest()


def verify_proof(nonce: str, expected: str, key: bytes) -> bool:
    return hmac.compare_digest(proof(nonce, key), expected)
