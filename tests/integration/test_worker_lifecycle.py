"""Worker lifecycle: Job Object tree kill, timeout, cancellation, success."""

from __future__ import annotations

import subprocess
import sys
import threading
import time
from contextlib import suppress
from pathlib import Path

import psutil
import pytest

from orion.domain.models import Limits
from orion.infrastructure.workers.job_object import JobObject
from orion.infrastructure.workers.runner import ProcessWorker

pytestmark = pytest.mark.integration

ROOT = Path(__file__).resolve().parents[2]


def test_worker_runs_capability_and_parses_result():
    result = ProcessWorker().run(
        "workspace_inspect:main", {"path": str(ROOT / "src"), "max_depth": 2}
    )
    assert result.success, result.crash or result.error
    assert result.parsed is not None
    assert result.parsed["success"] is True
    assert result.parsed["output"]["counts"]["total"] > 0
    assert result.timed_out is False
    assert result.cancelled is False


def test_worker_timeout_terminates_tree():
    result = ProcessWorker(Limits(timeout_ms=1)).run("workspace_inspect:main", {"path": str(ROOT)})
    assert result.timed_out is True
    assert result.success is False
    assert "timeout" in (result.crash or "")


def test_worker_cancellation_terminates_tree(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.chdir(ROOT)  # the worker subprocess imports tests.fakes from cwd
    worker = ProcessWorker(module_root="tests.fakes")
    box: dict[str, object] = {}

    def target() -> None:
        box["result"] = worker.run("slow_worker:main", {"seconds": 30})

    thread = threading.Thread(target=target, daemon=True)
    thread.start()
    time.sleep(1.0)
    worker.cancel()
    thread.join(timeout=15)

    assert not thread.is_alive()
    result = box["result"]
    assert result.cancelled is True  # type: ignore[union-attr]
    assert result.success is False  # type: ignore[union-attr]


def test_job_object_kill_on_close_kills_process_tree():
    parent = subprocess.Popen(
        [
            sys.executable,
            "-c",
            "import subprocess, sys, time; "
            "p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)']); "
            "print(p.pid, flush=True); time.sleep(60)",
        ],
        stdout=subprocess.PIPE,
        text=True,
    )
    grandchild_pid = 0
    try:
        job = JobObject("OrionTestTree")
        try:
            job.assign_process(parent.pid)
            assert parent.stdout is not None
            grandchild_pid = int(parent.stdout.readline().strip())
            assert psutil.pid_exists(parent.pid)
            assert psutil.pid_exists(grandchild_pid)
        finally:
            job.close()  # kill-on-close
        parent.wait(timeout=10)
        with suppress(psutil.NoSuchProcess):
            psutil.Process(grandchild_pid).wait(timeout=10)
    finally:
        if parent.poll() is None:
            parent.kill()
