"""Supervisor Stop: persisted first, hung resident's job tree killed, under 2 s."""

from __future__ import annotations

import sys
import time
import uuid
from pathlib import Path

import pytest

from orion.supervisor.resident_process import ResidentProcess
from orion.supervisor.stop import stop_resident
from orion.supervisor.stop_controller import StopController

pytestmark = pytest.mark.integration


def test_stop_kills_hung_resident_job_within_2s(tmp_path: Path) -> None:
    # A "resident" that never answers a pipe (hung), with a grandchild.
    hung = [
        sys.executable,
        "-c",
        "import subprocess, sys, time; "
        "subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)']); "
        "time.sleep(60)",
    ]
    resident = ResidentProcess(hung, job_name=f"OrionTestJob-{uuid.uuid4().hex[:8]}")
    resident.start()
    controller = StopController(tmp_path / "stop.json")
    started = time.monotonic()
    outcome = stop_resident(
        stop_controller=controller,
        resident=resident,
        pipe_name=f"orion-none-{uuid.uuid4().hex[:8]}",
        ack_timeout_s=1.0,
    )
    elapsed = time.monotonic() - started
    try:
        assert outcome["acked"] is False  # nothing answered
        assert outcome["terminated"] is True
        assert outcome["within_2s"] is True
        assert elapsed < 2.0
        assert outcome["persisted"] is True
        assert controller.is_stopped()
        resident.wait(timeout_s=10)
        assert not resident.is_alive()  # job tree terminated
    finally:
        resident.close()
