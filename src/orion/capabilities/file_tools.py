"""File write/delete capabilities (Phase 4).

Writes are atomic: content goes to a temp file in the SAME directory (same
volume), is fsynced, then renamed over the target with os.replace - a reader
never sees a partial file. The gateway snapshots the pre-image BEFORE
dispatch (UndoPolicy.SNAPSHOT), and undo restores it.
"""

from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from orion.capabilities.base import Capability, CapabilityResult
from orion.domain.models import CapabilitySpec, Limits
from orion.shared.enums import Effect, UndoPolicy


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


@dataclass
class FileWrite(Capability):
    spec: CapabilitySpec = field(
        default_factory=lambda: CapabilitySpec(
            id="file.write",
            version="1.0.0",
            description="Write content to a file atomically (temp file + rename).",
            input_schema={
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "content": {"type": "string"},
                },
                "required": ["path", "content"],
                "additionalProperties": False,
            },
            output_schema={
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "bytes": {"type": "integer"},
                    "sha256": {"type": "string"},
                },
            },
            effects=Effect.IDEMPOTENT,
            undo=UndoPolicy.SNAPSHOT,
            limits=Limits(timeout_ms=30_000, max_output_bytes=262_144),
            reconcile=True,
            entrypoint="file_tools:write",
            user_description="Write a file (with a snapshot so it can be undone).",
        )
    )

    def __call__(self, args: dict[str, Any]) -> CapabilityResult:
        path = Path(args["path"]).resolve()
        content = str(args["content"])
        data = content.encode("utf-8")
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_name(path.name + ".orion-write.tmp")
        try:
            with temp.open("wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp, path)  # atomic on the same volume
        finally:
            temp.unlink(missing_ok=True)
        return CapabilityResult(
            success=True,
            output={"path": str(path), "bytes": len(data), "sha256": _sha256(path)},
        )


@dataclass
class FileDelete(Capability):
    spec: CapabilitySpec = field(
        default_factory=lambda: CapabilitySpec(
            id="file.delete",
            version="1.0.0",
            description="Delete a file (the gateway snapshots it first).",
            input_schema={
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
                "additionalProperties": False,
            },
            output_schema={
                "type": "object",
                "properties": {"path": {"type": "string"}, "deleted": {"type": "boolean"}},
            },
            effects=Effect.NONE,
            undo=UndoPolicy.SNAPSHOT,
            limits=Limits(timeout_ms=30_000, max_output_bytes=262_144),
            reconcile=True,
            entrypoint="file_tools:delete",
            user_description="Delete a file (with a snapshot so it can be undone).",
        )
    )

    def __call__(self, args: dict[str, Any]) -> CapabilityResult:
        path = Path(args["path"]).resolve()
        if not path.exists():
            return CapabilityResult(success=False, error=f"File not found: {path}")
        if not path.is_file():
            return CapabilityResult(success=False, error=f"Not a file: {path}")
        path.unlink()
        return CapabilityResult(success=True, output={"path": str(path), "deleted": True})


@dataclass
class FileRead(Capability):
    spec: CapabilitySpec = field(
        default_factory=lambda: CapabilitySpec(
            id="file.read",
            version="1.0.0",
            description="Read a text file (bounded) from the workspace.",
            input_schema={
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "max_bytes": {"type": "integer", "minimum": 1},
                    "line_numbers": {
                        "type": "boolean",
                        "default": False,
                        "description": "prefix each line with its 1-based number",
                    },
                },
                "required": ["path"],
                "additionalProperties": False,
            },
            output_schema={
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "text": {"type": "string"},
                    "truncated": {"type": "boolean"},
                    "sha256": {"type": "string"},
                },
            },
            effects=Effect.READ_ONLY,
            undo=UndoPolicy.NONE,
            limits=Limits(timeout_ms=10_000, max_output_bytes=262_144),
            reconcile=False,
            entrypoint="file_tools:read",
            user_description="Read a file.",
        )
    )

    def __call__(self, args: dict[str, Any]) -> CapabilityResult:
        path = Path(args["path"]).resolve()
        if not path.is_file():
            return CapabilityResult(success=False, error=f"File not found: {path}")
        limit = min(
            int(args.get("max_bytes") or self.spec.limits.max_output_bytes),
            self.spec.limits.max_output_bytes,
        )
        data = path.read_bytes()
        truncated = len(data) > limit
        text = data[:limit].decode("utf-8", "replace")
        if args.get("line_numbers"):
            text = "\n".join(
                f"{number:>5}  {line}" for number, line in enumerate(text.splitlines(), start=1)
            )
        return CapabilityResult(
            success=True,
            output={
                "path": str(path),
                "text": text,
                "truncated": truncated,
                "sha256": hashlib.sha256(data).hexdigest(),
            },
        )


def write(args: dict[str, Any]) -> CapabilityResult:
    return FileWrite()(args)


def read(args: dict[str, Any]) -> CapabilityResult:
    return FileRead()(args)


def delete(args: dict[str, Any]) -> CapabilityResult:
    return FileDelete()(args)
