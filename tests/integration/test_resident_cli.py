"""Resident CLI: installed mode refuses to start unelevated."""

from __future__ import annotations

from pathlib import Path

import pytest

from orion.resident.main import main

pytestmark = pytest.mark.integration


def test_require_elevation_refuses_unelevated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr("orion.infrastructure.os.windows.elevation.is_elevated", lambda: False)
    code = main(
        [
            "--serve",
            "--require-elevation",
            "--db",
            str(tmp_path / "orion.db"),
            "--stop-state",
            str(tmp_path / "stop.json"),
        ]
    )
    assert code == 5
    assert not (tmp_path / "orion.db").exists()  # refused before any state


def test_dev_mode_does_not_require_elevation():
    from orion.infrastructure.os.windows.elevation import check_elevation

    assert check_elevation(required=False, elevated=False).ok is True
