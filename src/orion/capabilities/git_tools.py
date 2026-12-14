"""Git snapshot/diff capabilities (Phase 4). Read-only inspection.

git.snapshot records HEAD, branch, staged/unstaged/untracked state and a hash
of the working diff (so "did anything change?" is answerable without storing
the diff). git.diff returns the diff itself, bounded by the capability limits.
Both are read-only: they are allowed in every phase and need no snapshot.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from orion.capabilities.base import Capability, CapabilityResult
from orion.domain.models import CapabilitySpec, Limits
from orion.shared.enums import Effect, UndoPolicy

MAX_UNTRACKED = 1000


def _repo(path: str) -> Any:
    from git import InvalidGitRepositoryError, NoSuchPathError, Repo

    try:
        return Repo(Path(path).resolve(), search_parent_directories=True)
    except (InvalidGitRepositoryError, NoSuchPathError) as exc:
        raise ValueError(f"Not a git repository: {path}") from exc


def _state(repo: Any) -> dict[str, Any]:
    head = repo.head.commit.hexsha if repo.head.is_valid() else None
    if not repo.head.is_valid():
        branch = None
    elif repo.head.is_detached:
        branch = "DETACHED"
    else:
        branch = repo.active_branch.name
    staged = sorted({item.a_path for item in repo.index.diff("HEAD")}) if head else []
    unstaged = sorted({item.a_path for item in repo.index.diff(None)})
    untracked = sorted(repo.untracked_files)[:MAX_UNTRACKED]
    diff_text = repo.git.diff("HEAD") if head else repo.git.diff()
    return {
        "head": head,
        "branch": branch,
        "staged": staged,
        "unstaged": unstaged,
        "untracked": untracked,
        "dirty": bool(staged or unstaged or untracked),
        "diff_sha256": hashlib.sha256(diff_text.encode("utf-8", "replace")).hexdigest(),
    }


@dataclass
class GitSnapshot(Capability):
    spec: CapabilitySpec = field(
        default_factory=lambda: CapabilitySpec(
            id="git.snapshot",
            version="1.0.0",
            description="Record repository HEAD, dirty state and untracked files.",
            input_schema={
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
                "additionalProperties": False,
            },
            output_schema={
                "type": "object",
                "properties": {
                    "head": {"type": ["string", "null"]},
                    "branch": {"type": ["string", "null"]},
                    "dirty": {"type": "boolean"},
                    "diff_sha256": {"type": "string"},
                },
            },
            effects=Effect.READ_ONLY,
            undo=UndoPolicy.NONE,
            limits=Limits(timeout_ms=30_000, max_output_bytes=262_144),
            reconcile=False,
            entrypoint="git_tools:snapshot",
            user_description="Record the repository state before changes.",
        )
    )

    def __call__(self, args: dict[str, Any]) -> CapabilityResult:
        try:
            repo = _repo(args["path"])
        except ValueError as exc:
            return CapabilityResult(success=False, error=str(exc))
        return CapabilityResult(success=True, output=_state(repo))


@dataclass
class GitDiff(Capability):
    spec: CapabilitySpec = field(
        default_factory=lambda: CapabilitySpec(
            id="git.diff",
            version="1.0.0",
            description="Show the diff of uncommitted changes in a repository.",
            input_schema={
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
                "additionalProperties": False,
            },
            output_schema={
                "type": "object",
                "properties": {
                    "diff": {"type": "string"},
                    "truncated": {"type": "boolean"},
                    "untracked": {"type": "array"},
                },
            },
            effects=Effect.READ_ONLY,
            undo=UndoPolicy.NONE,
            limits=Limits(timeout_ms=30_000, max_output_bytes=262_144),
            reconcile=False,
            entrypoint="git_tools:diff",
            user_description="Show what changed in a repository.",
        )
    )

    def __call__(self, args: dict[str, Any]) -> CapabilityResult:
        try:
            repo = _repo(args["path"])
        except ValueError as exc:
            return CapabilityResult(success=False, error=str(exc))
        diff = repo.git.diff("HEAD") if repo.head.is_valid() else repo.git.diff()
        encoded = diff.encode("utf-8", "replace")
        limit = self.spec.limits.max_output_bytes
        truncated = len(encoded) > limit
        if truncated:
            diff = encoded[:limit].decode("utf-8", "replace")
        return CapabilityResult(
            success=True,
            output={
                "diff": diff,
                "truncated": truncated,
                "untracked": sorted(repo.untracked_files)[:MAX_UNTRACKED],
            },
        )


def snapshot(args: dict[str, Any]) -> CapabilityResult:
    return GitSnapshot()(args)


def diff(args: dict[str, Any]) -> CapabilityResult:
    return GitDiff()(args)
