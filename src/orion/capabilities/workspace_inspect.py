"""Workspace inspection — read-only (Phase 3).

Lists files, computes counts via HOST code (model prose never trusted).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from orion.capabilities.base import Capability, CapabilityResult
from orion.domain.models import CapabilitySpec, Limits
from orion.shared.enums import Effect, UndoPolicy


@dataclass
class WorkspaceInspect(Capability):
    spec: CapabilitySpec = field(
        default_factory=lambda: CapabilitySpec(
            id="workspace.inspect",
            version="1.0.0",
            description="List workspace files and compute host-verified counts.",
            input_schema={
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "max_depth": {"type": "integer", "default": 3},
                },
                "required": ["path"],
            },
            output_schema={
                "type": "object",
                "properties": {
                    "files": {"type": "array", "items": {"type": "string"}},
                    "counts": {"type": "object"},
                },
            },
            effects=Effect.READ_ONLY,
            undo=UndoPolicy.NONE,
            limits=Limits(timeout_ms=10_000, max_output_bytes=262_144, max_files=10_000),
            reconcile=False,
            entrypoint="workspace_inspect:main",
            user_description="Inspect a workspace and list its files.",
        )
    )

    def __call__(self, args: dict[str, Any]) -> CapabilityResult:
        root = Path(args["path"])
        max_depth = int(args.get("max_depth", 3))
        if not root.exists():
            return CapabilityResult(success=False, error=f"Path not found: {root}")

        files: list[str] = []
        for p in root.rglob("*"):
            try:
                rel = p.relative_to(root)
            except ValueError:
                continue
            if len(rel.parts) > max_depth:
                continue
            if ".git" in rel.parts or "__pycache__" in rel.parts:
                continue
            if p.is_file():
                files.append(str(rel))
            if len(files) >= 10_000:
                break

        files.sort()
        counts = {
            "total": len(files),
            "by_extension": {},
        }
        by_ext: dict[str, int] = {}
        for f in files:
            suffix = Path(f).suffix or "(none)"
            by_ext[suffix] = by_ext.get(suffix, 0) + 1
        counts["by_extension"] = by_ext

        return CapabilityResult(
            success=True,
            output={"files": files, "counts": counts},
        )


def main(args: dict[str, Any]) -> CapabilityResult:
    return WorkspaceInspect()(args)
