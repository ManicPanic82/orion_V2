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
    run = sub.add_parser(
        "run", help="launch the resident in a Job Object and listen for the global Stop hotkey"
    )
    run.add_argument("--resident-exe", type=Path, default=None)
    run.add_argument("--pipe-name", default="orion-resident")
    run.add_argument("--no-hotkey", action="store_true")
    args = parser.parse_args(argv)

    if args.command == "run":
        return _run_supervised(args)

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


def _run_supervised(args: argparse.Namespace) -> int:
    import sys

    from orion.infrastructure.os.windows.hotkey import HotkeyListener
    from orion.supervisor.resident_process import ResidentProcess
    from orion.supervisor.stop import stop_resident

    exe = args.resident_exe
    if exe is None:
        candidate = Path(sys.executable).with_name("OrionResident.exe")
        exe = candidate if candidate.exists() else None
    if exe is None or not Path(exe).exists():
        print(
            json.dumps({"error": "OrionResident.exe not found; pass --resident-exe"}),
            file=sys.stderr,
        )
        return 2

    controller = StopController(args.stop_state)
    resident = ResidentProcess([str(exe), "--serve", "--pipe-name", args.pipe_name])
    pid = resident.start()
    print(json.dumps({"supervising_pid": pid}), flush=True)

    def on_stop() -> None:
        outcome = stop_resident(
            stop_controller=controller, resident=resident, pipe_name=args.pipe_name
        )
        print(json.dumps(outcome), flush=True)

    listener = None
    if not args.no_hotkey:
        listener = HotkeyListener(on_stop)
        if listener.start():
            print(json.dumps({"hotkey": "registered"}), flush=True)
        else:
            print(json.dumps({"warning": "hotkey registration failed"}), file=sys.stderr)
            listener = None
    try:
        resident.wait()
    except KeyboardInterrupt:
        stop_resident(stop_controller=controller, resident=resident, pipe_name=args.pipe_name)
    finally:
        if listener is not None:
            listener.stop()
        resident.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
