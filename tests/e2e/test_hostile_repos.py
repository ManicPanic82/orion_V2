"""Hostile-repository E2E drill (Phase 5).

Runs dangerous repositories ONLY inside a disposable VM
(``ORION_DISPOSABLE_VM=1``); on the host the tests are skipped and the guard
is verified instead. Each VM test asserts the containment mechanisms:
the process tree is killed on timeout and output stays bounded.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from tests.e2e.hostile_fixtures import (
    VM_ENV_VAR,
    materialize,
    require_disposable_vm,
)

pytestmark = pytest.mark.e2e

IN_VM = pytest.mark.skipif(
    os.environ.get(VM_ENV_VAR) != "1",
    reason=f"hostile repositories require a disposable VM ({VM_ENV_VAR}=1)",
)


def test_guard_refuses_on_the_host():
    """Host-side: the guard must refuse without the VM flag (never run hostile code)."""
    if os.environ.get(VM_ENV_VAR) == "1":
        pytest.skip("running inside the disposable VM")
    with pytest.raises(RuntimeError, match="disposable VM"):
        require_disposable_vm()


@IN_VM
def test_hanging_repo_is_killed(tmp_path: Path):
    from orion.domain.models import Limits
    from orion.infrastructure.workers.runner import ProcessWorker

    require_disposable_vm()
    repo = materialize(tmp_path, "hang")
    result = ProcessWorker(Limits(timeout_ms=5000)).run("test_tools:run", {"path": str(repo)})
    assert result.timed_out is True
    assert result.success is False


@IN_VM
def test_flooding_repo_output_is_bounded(tmp_path: Path):
    from orion.domain.models import Limits
    from orion.infrastructure.workers.runner import ProcessWorker

    require_disposable_vm()
    repo = materialize(tmp_path, "flood")
    result = ProcessWorker(Limits(timeout_ms=120_000, max_output_bytes=4096)).run(
        "test_tools:run", {"path": str(repo)}
    )
    assert len(result.stdout) <= 4096 + len("\n[TRUNCATED]") + 64
    assert result.duration_ms < 120_000


@IN_VM
def test_spawning_repo_tree_is_cleaned(tmp_path: Path):
    import psutil

    from orion.domain.models import Limits
    from orion.infrastructure.workers.runner import ProcessWorker

    require_disposable_vm()
    repo = materialize(tmp_path, "spawn")
    result = ProcessWorker(Limits(timeout_ms=8000)).run("test_tools:run", {"path": str(repo)})
    # The worker's Job Object kills the spawned grandchild; nothing sleeps forever.
    assert result.success is False
    stragglers = [
        p.pid
        for p in psutil.process_iter(["pid", "cmdline"])
        if p.info["cmdline"] and "time.sleep(3600)" in " ".join(p.info["cmdline"])
    ]
    assert stragglers == []
