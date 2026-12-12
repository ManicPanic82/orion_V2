"""Supervisor entry point — Phase 0: stop-state inspection and Stop.

``status`` reports the persisted stop state. ``stop`` executes the §5.5
stop sequence (persisted via StopController) so a restart/logon does NOT
resume work. ``resume`` is the explicit user action that clears it.
Hotkey/tray/Job-Ownership arrive with the Phase 1 supervisor process.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from orion.supervisor.stop_controller import StopController


def default_stop_state_path() -> Path:
    base = Path(os.environ.get("LOCALAPPDATA", "."))
    return base / "Orion" / "stop-state.json"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="orion-supervisor", description=__doc__)
    parser.add_argument("--stop-state", type=Path, default=default_stop_state_path())
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("status", help="print persisted stop state")
    sub.add_parser("stop", help="stop all work and persist the stopped state")
    sub.add_parser("resume", help="explicitly clear the stopped state")
    args = parser.parse_args(argv)

    controller = StopController(args.stop_state)
    if args.command == "status":
        print(json.dumps({"stopped": controller.is_stopped()}))
        return 0
    if args.command == "stop":
        state = controller.stop()
        print(json.dumps(state, indent=2))
        return 0
    controller.clear()
    print(json.dumps({"stopped": False}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
