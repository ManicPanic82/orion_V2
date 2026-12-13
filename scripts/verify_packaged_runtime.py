#!/usr/bin/env python3
"""Verify the packaged Orion runtime (Spike C evidence, stdlib + pywin32).

Checks, and records to phase0/results/spike-c-packaging.json:
1. dist/Orion/_internal/sqlite3.dll is byte-identical to the vendored
   hash-verified DLL (>= 3.51.3 floor).
2. The packaged resident boots, reports SQLite >= 3.51.3, serves the DACL
   pipe, answers status/stop over the handshake, and shuts down cleanly.
3. The packaged UI starts offscreen and exits 0 (--smoke).

Run from the repo root after ``pyinstaller packaging/orion.spec``:
    python scripts/verify_packaged_runtime.py
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist" / "Orion"
VENDORED = ROOT / "vendor" / "sqlite3" / "sqlite3.dll"
OUT = ROOT / "phase0" / "results" / "spike-c-packaging.json"
FLOOR = "3.51.3"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def version_tuple(text: str) -> tuple[int, ...]:
    return tuple(int(part) for part in text.split(".") if part.isdigit())


def main() -> int:
    from orion.infrastructure.ipc.session import open_session

    checks: dict[str, Any] = {}
    ok = True

    packaged_dll = DIST / "_internal" / "sqlite3.dll"
    checks["packaged_sqlite_dll"] = {
        "path": str(packaged_dll.relative_to(ROOT)),
        "sha256": sha256(packaged_dll) if packaged_dll.exists() else None,
        "vendored_sha256": sha256(VENDORED),
        "matches_vendored": packaged_dll.exists() and sha256(packaged_dll) == sha256(VENDORED),
    }
    ok &= bool(checks["packaged_sqlite_dll"]["matches_vendored"])

    tmp = Path(tempfile.mkdtemp(prefix="orion-spikec-"))
    pipe_name = f"orion-spikec-{uuid.uuid4().hex[:8]}"
    resident = DIST / "OrionResident.exe"
    proc = subprocess.Popen(
        [
            str(resident),
            "--serve",
            "--pipe-name",
            pipe_name,
            "--db",
            str(tmp / "orion.db"),
            "--stop-state",
            str(tmp / "stop-state.json"),
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    resident_checks: dict[str, Any] = {"pipe_name": pipe_name, "exit_code": None}
    try:
        with open_session(pipe_name, timeout_s=30.0) as client:
            client.send({"op": "status"})
            status = client.recv()
            client.send({"op": "stop"})
            stop = client.recv()
            client.send({"op": "shutdown"})
            shutdown = client.recv()
        resident_checks.update(
            {
                "status": status,
                "stop_ok": bool(stop.get("ok")),
                "stopped_state_persisted": (tmp / "stop-state.json").exists(),
                "shutdown_ok": bool(shutdown.get("ok")),
                "sqlite_meets_floor": version_tuple(str(status.get("sqlite_version")))
                >= version_tuple(FLOOR),
            }
        )
        resident_checks["exit_code"] = proc.wait(timeout=30)
    finally:
        if proc.poll() is None:
            proc.kill()
        stdout = proc.stdout.read() if proc.stdout is not None else ""
        resident_checks["stdout_head"] = stdout.splitlines()[:4]
    ok &= bool(resident_checks["sqlite_meets_floor"])
    ok &= resident_checks["exit_code"] == 0
    ok &= resident_checks["stop_ok"] and resident_checks["shutdown_ok"]
    checks["packaged_resident"] = resident_checks

    ui_env = {**os.environ, "QT_QPA_PLATFORM": "offscreen"}
    ui = subprocess.run(
        [str(DIST / "Orion.exe"), "--smoke"],
        env=ui_env,
        timeout=120,
        capture_output=True,
        text=True,
    )
    checks["packaged_ui_smoke"] = {
        "command": "Orion.exe --smoke (QT_QPA_PLATFORM=offscreen)",
        "exit_code": ui.returncode,
        "stderr_tail": (ui.stderr or "").splitlines()[-5:],
    }
    ok &= ui.returncode == 0

    supervisor = subprocess.run(
        [str(DIST / "OrionSupervisor.exe"), "--stop-state", str(tmp / "sup-stop.json"), "status"],
        timeout=120,
        capture_output=True,
        text=True,
    )
    checks["packaged_supervisor"] = {
        "command": "OrionSupervisor.exe status",
        "exit_code": supervisor.returncode,
        "stdout": (supervisor.stdout or "").strip(),
    }
    ok &= supervisor.returncode == 0 and '"stopped": false' in (supervisor.stdout or "")

    evidence = {
        "suite": "orion.phase0.spike_c_packaging",
        "schema_version": 1,
        "recorded_at": datetime.now(UTC).isoformat(),
        "python": sys.version,
        "pyinstaller_build": "packaging/orion.spec (one-folder: Orion.exe + OrionResident.exe + OrionSupervisor.exe)",
        "overall": "PASSED" if ok else "FAILED",
        "checks": checks,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(evidence, indent=2), encoding="utf-8")
    print(json.dumps(evidence, indent=2))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
