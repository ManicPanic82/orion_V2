"""Supervisor CLI tests — stop persists across invocations, resume clears."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from orion.supervisor.main import main
from orion.supervisor.stop_controller import StopController

pytestmark = pytest.mark.integration


def test_stop_persists_and_resume_clears(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    state_path = tmp_path / "stop-state.json"

    assert main(["--stop-state", str(state_path), "status"]) == 0
    assert json.loads(capsys.readouterr().out) == {"stopped": False}

    assert main(["--stop-state", str(state_path), "stop"]) == 0
    stopped = json.loads(capsys.readouterr().out)
    assert stopped["stopped"] is True

    # Fresh controller (new process) must still see the stopped state.
    assert StopController(state_path).is_stopped() is True

    assert main(["--stop-state", str(state_path), "resume"]) == 0
    assert json.loads(capsys.readouterr().out) == {"stopped": False}
    assert StopController(state_path).is_stopped() is False
    assert not state_path.exists()
