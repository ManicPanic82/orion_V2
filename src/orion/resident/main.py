"""Resident entry point.

Default: run the startup gate (SQLite version -> stop state -> migrations)
and print the report as JSON. ``--serve`` additionally serves the
DACL-protected named pipe (status/stop/ping/shutdown) after the gate.
Exits non-zero when the SQLite runtime is too old, so a bad install fails
closed instead of writing action records. The asyncio resident loop
arrives in Phase 1.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from orion.infrastructure.persistence.sqlite.connection import SQLiteVersionError
from orion.resident.bootstrap import bootstrap


def default_db_path() -> Path:
    base = Path(os.environ.get("LOCALAPPDATA", "."))
    return base / "Orion" / "orion.db"


def default_stop_state_path() -> Path:
    base = Path(os.environ.get("LOCALAPPDATA", "."))
    return base / "Orion" / "stop-state.json"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="orion-resident", description=__doc__)
    parser.add_argument("--db", type=Path, default=default_db_path())
    parser.add_argument("--stop-state", type=Path, default=default_stop_state_path())
    parser.add_argument(
        "--serve", action="store_true", help="serve the resident named pipe after bootstrap"
    )
    parser.add_argument("--pipe-name", default="orion-resident")
    args = parser.parse_args(argv)
    try:
        report = bootstrap(args.db, args.stop_state)
    except SQLiteVersionError as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 2
    if not args.serve:
        print(json.dumps(report, indent=2))
        return 0

    from orion.resident.service import ResidentService, default_status_provider

    service = ResidentService(
        default_status_provider(args.db, args.stop_state),
        args.stop_state,
        pipe_name=args.pipe_name,
    )
    print(json.dumps({**report, "serving": args.pipe_name}), flush=True)
    service.serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
