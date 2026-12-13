"""Single-instance mutex: second resident refuses to start."""

from __future__ import annotations

import uuid
from pathlib import Path

import pytest

from orion.infrastructure.os.windows.single_instance import AlreadyRunning, SingleInstance
from orion.resident.main import main

pytestmark = pytest.mark.integration


def _unique() -> str:
    return f"Local\\OrionTest-{uuid.uuid4().hex[:8]}"


def test_second_acquire_fails_until_released():
    name = _unique()
    first = SingleInstance(name).acquire()
    try:
        with pytest.raises(AlreadyRunning):
            SingleInstance(name).acquire()
    finally:
        first.release()
    with SingleInstance(name):
        pass


def test_resident_serve_refuses_second_instance(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    name = _unique()
    monkeypatch.setenv("ORION_RUNTIME__SINGLE_INSTANCE_MUTEX", name)
    with SingleInstance(name):
        code = main(
            [
                "--serve",
                "--db",
                str(tmp_path / "orion.db"),
                "--stop-state",
                str(tmp_path / "stop.json"),
            ]
        )
    assert code == 3  # refused before touching SQLite or the pipe
