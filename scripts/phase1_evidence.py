#!/usr/bin/env python3
"""Measure idle CPU/memory of the packaged resident (Phase 1 evidence).

Runs dist/Orion/OrionResident.exe with a unique pipe and a temp database,
lets it settle, samples CPU over 6 s and RSS, then shuts it down through the
pipe. Records phase1/results/runtime-idle.json against the Phase 1
thresholds (<1% CPU, <300 MB excluding the model).

Requires a built package: python -m PyInstaller packaging/orion.spec --noconfirm
"""

from __future__ import annotations

import json
import subprocess
import tempfile
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
RESIDENT = ROOT / "dist" / "Orion" / "OrionResident.exe"
OUT = ROOT / "phase1" / "results" / "runtime-idle.json"
THRESHOLDS = {"cpu_percent": 1.0, "rss_mb": 300.0}
SAMPLE_SECONDS = 6.0


def main() -> int:
    import psutil

    from orion.infrastructure.ipc.session import open_session

    if not RESIDENT.exists():
        print(f"Missing {RESIDENT}; build with: python -m PyInstaller packaging/orion.spec")
        return 1
    tmp = Path(tempfile.mkdtemp(prefix="orion-phase1-"))
    pipe_name = f"orion-perf-{uuid.uuid4().hex[:8]}"
    proc = subprocess.Popen(
        [
            str(RESIDENT),
            "--serve",
            "--pipe-name",
            pipe_name,
            "--db",
            str(tmp / "orion.db"),
            "--stop-state",
            str(tmp / "stop.json"),
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    record: dict[str, Any] = {
        "suite": "orion.phase1.idle",
        "recorded_at": datetime.now(UTC).isoformat(),
        "artifact": str(RESIDENT.relative_to(ROOT)),
        "thresholds": THRESHOLDS,
        "sample_seconds": SAMPLE_SECONDS,
    }
    try:
        deadline = time.monotonic() + 60
        status: dict[str, Any] | None = None
        while status is None:
            try:
                with open_session(pipe_name, timeout_s=0.5) as client:
                    client.send({"op": "status"})
                    status = client.recv()
            except Exception:
                if time.monotonic() > deadline:
                    raise
        record["status_at_idle"] = {
            key: status.get(key) for key in ("paused", "pending_jobs", "running_jobs", "stay_awake")
        }

        process = psutil.Process(proc.pid)
        process.cpu_percent(None)
        time.sleep(1.0)
        cpu = process.cpu_percent(interval=SAMPLE_SECONDS)
        rss_mb = round(process.memory_info().rss / (1024 * 1024), 1)
        children = len(process.children(recursive=True))

        record.update(
            {
                "idle_cpu_percent": cpu,
                "rss_mb": rss_mb,
                "child_processes": children,
                "cpu_ok": cpu < THRESHOLDS["cpu_percent"],
                "memory_ok": rss_mb < THRESHOLDS["rss_mb"],
            }
        )
        record["passed"] = bool(record["cpu_ok"] and record["memory_ok"] and children == 0)

        with open_session(pipe_name, timeout_s=2.0) as client:
            client.send({"op": "shutdown"})
            client.recv()
        record["exit_code"] = proc.wait(timeout=30)
    finally:
        if proc.poll() is None:
            proc.kill()
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(json.dumps(record, indent=2), encoding="utf-8")
    print(json.dumps(record, indent=2))
    return 0 if record.get("passed") else 1


if __name__ == "__main__":
    raise SystemExit(main())
