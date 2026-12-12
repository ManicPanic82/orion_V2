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
