"""IPC framing tests — 4-byte LE length prefix + UTF-8 JSON, 8 MiB cap."""

from __future__ import annotations

import pytest

from orion.infrastructure.ipc.framing import (
    MAX_FRAME,
    dumps,
    loads,
    pack,
    unpack,
    unpack_length,
)

pytestmark = pytest.mark.unit


def test_pack_unpack_roundtrip():
    envelope = {"v": 1, "type": "command", "name": "SubmitIntent", "payload": {"x": 1}}
    frame = pack(envelope)
    length = unpack_length(frame[:4])
    assert length == len(frame) - 4
    assert loads(frame[4:]) == envelope
    assert unpack(frame) == envelope


def test_unpack_rejects_truncated_or_mismatched_frames():
    with pytest.raises(ValueError, match="too short"):
        unpack(b"\x01\x02")
    frame = pack({"ok": True})
    with pytest.raises(ValueError, match="mismatch"):
        unpack(frame[:-1])


def test_dumps_loads_roundtrip():
    envelope = {"v": 1, "payload": {"nested": [1, 2, 3]}}
    assert loads(dumps(envelope)) == envelope


def test_oversize_frame_rejected():
    with pytest.raises(ValueError, match="Frame too large"):
        pack({"blob": "x" * (MAX_FRAME + 1)})
    import struct

    with pytest.raises(ValueError, match="Frame too large"):
        unpack_length(struct.pack("<I", MAX_FRAME + 1))
