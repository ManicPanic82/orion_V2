"""Framing — 4-byte LE length prefix + UTF-8 JSON.

Max control frame 8 MiB. Larger payloads spill to disk with artifact_id.
"""

from __future__ import annotations

import json
import struct
from typing import Any

MAX_FRAME = 8 * 1024 * 1024


def pack(envelope: dict[str, Any]) -> bytes:
    payload = json.dumps(envelope, separators=(",", ":")).encode("utf-8")
    if len(payload) > MAX_FRAME:
        raise ValueError(f"Frame too large: {len(payload)} > {MAX_FRAME}")
    return struct.pack("<I", len(payload)) + payload


def unpack_length(prefix: bytes) -> int:
    (length,) = struct.unpack("<I", prefix)
    if length > MAX_FRAME:
        raise ValueError(f"Frame too large: {length} > {MAX_FRAME}")
    return int(length)


def loads(data: bytes) -> dict[str, Any]:
    parsed: dict[str, Any] = json.loads(data.decode("utf-8"))
    return parsed


def dumps(envelope: dict[str, Any]) -> bytes:
    return json.dumps(envelope, separators=(",", ":")).encode("utf-8")


def unpack(data: bytes) -> dict[str, Any]:
    """Inverse of pack(): validate the length prefix, then parse the JSON."""
    if len(data) < 4:
        raise ValueError(f"Frame too short: {len(data)} bytes")
    length = unpack_length(data[:4])
    payload = data[4:]
    if len(payload) != length:
        raise ValueError(f"Frame length mismatch: prefix {length}, payload {len(payload)}")
    return loads(payload)
