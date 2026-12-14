"""Resident bootstrap — runs FIRST on startup.

Order: verify SQLite ≥3.51.3 → read stop state → migrations → only then
accept work. UNKNOWN-action reconciliation happens in the recovery use
case once the resident loop starts (Phase 1+); bootstrap records what it
found in the stop state so nothing resumes silently.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from orion.infrastructure.persistence.sqlite.connection import require_sqlite_version
from orion.infrastructure.persistence.sqlite.migrations import get_schema_version, migrate
from orion.shared.phase_features import set_current_phase
from orion.shared.version import CURRENT_PHASE


def check_sqlite_version() -> str:
    """Fail closed unless the linked SQLite is ≥3.51.3 (see connection.py)."""
    return require_sqlite_version()


def read_stop_state(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"stopped": False, "interrupted": [], "unknown_actions": []}
    try:
        data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {"stopped": False, "interrupted": [], "unknown_actions": []}
    return data


def write_stop_state(path: Path, state: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(state), encoding="utf-8")
    tmp.replace(path)  # atomic


def bootstrap(db_path: Path, stop_state_path: Path) -> dict[str, Any]:
    """Verify versions, migrate, report stop state. Returns startup report."""
    set_current_phase(CURRENT_PHASE)  # RULE-A/B gates follow the build phase
    version = check_sqlite_version()
    stop = read_stop_state(stop_state_path)
    migrated_to = migrate(db_path)
    schema = get_schema_version(db_path)
    return {
        "sqlite_version": version,
        "schema_version": schema,
        "migrated_to": migrated_to,
        "stopped": bool(stop.get("stopped", False)),
        "unknown_actions": stop.get("unknown_actions", []),
    }
