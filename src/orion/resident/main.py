"""Resident entry point.

Default: run the startup gate (SQLite version -> stop state -> migrations)
and print the report as JSON. ``--serve`` additionally takes the
single-instance mutex and serves the DACL-protected named pipe
(status/stop/ping/shutdown) after the gate. Exits non-zero when the
SQLite runtime is too old, so a bad install fails closed instead of
writing action records. The asyncio resident loop arrives in Phase 1.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from pydantic import ValidationError

from orion.config import load_config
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
    parser.add_argument("--pipe-name", default=None)
    parser.add_argument(
        "--autostart",
        choices=["install", "remove", "status"],
        default=None,
        help="manage the optional logon-start scheduled task and exit",
    )
    parser.add_argument("--autostart-exe", type=Path, default=None)
    parser.add_argument(
        "--require-elevation",
        action="store_true",
        help="installed mode: refuse to start when not elevated (UAC)",
    )
    args = parser.parse_args(argv)

    from orion.infrastructure.os.windows.elevation import check_elevation

    elevation = check_elevation(args.require_elevation)
    if not elevation.ok:
        print(json.dumps({"error": elevation.reason}), file=sys.stderr)
        return 5

    if args.autostart is not None:
        from orion.infrastructure.os.windows.autostart import (
            autostart_installed,
            install_autostart,
            uninstall_autostart,
        )

        if args.autostart == "install":
            install_autostart(args.autostart_exe or Path(sys.executable))
        elif args.autostart == "remove":
            uninstall_autostart()
        print(json.dumps({"autostart": args.autostart, "installed": autostart_installed()}))
        return 0

    try:
        config = load_config()
    except (ValidationError, ValueError, OSError) as exc:
        print(json.dumps({"error": f"invalid config: {exc}"}), file=sys.stderr)
        return 4
    pipe_name = args.pipe_name or config.ipc.pipe_name

    guard = None
    if args.serve:
        from orion.infrastructure.os.windows.single_instance import (
            AlreadyRunning,
            SingleInstance,
        )

        guard = SingleInstance(config.runtime.single_instance_mutex)
        try:
            guard.acquire()
        except AlreadyRunning:
            print(json.dumps({"error": "resident_already_running"}), file=sys.stderr)
            return 3

    try:
        try:
            report = bootstrap(args.db, args.stop_state)
        except SQLiteVersionError as exc:
            print(json.dumps({"error": str(exc)}), file=sys.stderr)
            return 2
        if not args.serve:
            print(json.dumps(report, indent=2))
            return 0

        from urllib.parse import urlparse

        from orion.infrastructure.model.ollama_adapter import OllamaAdapter
        from orion.resident.runtime import ResidentRuntime

        ollama = urlparse(config.model.ollama_host)
        model = OllamaAdapter(
            host=ollama.hostname or "127.0.0.1",
            port=ollama.port or 11434,
            model_id=config.model.name,
            gpu_uuid=config.model.gpu_uuid,
            num_ctx=config.model.num_ctx,
        )
        runtime = ResidentRuntime(
            config, args.db, args.stop_state, pipe_name=pipe_name, model=model
        )
        print(json.dumps({**report, "serving": pipe_name}), flush=True)
        runtime.run()
        return 0
    finally:
        if guard is not None:
            guard.release()


if __name__ == "__main__":
    raise SystemExit(main())
