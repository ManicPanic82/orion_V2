"""Path resolution — resolve real paths before acting (PLAN.md §5.3).

Resolves symlinks/reparse points so logs and snapshots name the right file.
"""

from __future__ import annotations

from pathlib import Path


def resolve_real(path: str | Path) -> Path:
    return Path(path).resolve()


def is_within(path: Path, root: Path) -> bool:
    try:
        Path(path).resolve().relative_to(Path(root).resolve())
        return True
    except ValueError:
        return False
