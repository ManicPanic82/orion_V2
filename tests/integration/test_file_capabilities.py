"""Real file write/delete through the gateway, with snapshot-based undo."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from orion.application.use_cases.undo import undo_action
from orion.config import OrionConfig
from orion.infrastructure.persistence.sqlite.migrations import migrate
from orion.infrastructure.persistence.sqlite.uow import UnitOfWork
from orion.resident.runtime import ResidentRuntime
from orion.shared.safety import SafetyLevel

pytestmark = pytest.mark.integration


@pytest.fixture
def runtime_with_backup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[ResidentRuntime]:
    from orion.shared.phase_features import get_current_phase, set_current_phase

    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    db = tmp_path / "resident.db"
    migrate(db)
    previous = get_current_phase()
    set_current_phase(4)  # what bootstrap does for this build
    try:
        config = OrionConfig.model_validate({"backup": {"directory": str(tmp_path / "backups")}})
        runtime = ResidentRuntime(config, db, tmp_path / "stop.json", pipe_name="unused")
        assert runtime.safety_level >= SafetyLevel.FILE_GIT_WRITES
        yield runtime
    finally:
        set_current_phase(previous)


def _dispatch(runtime: ResidentRuntime, capability: str, args: dict) -> object:
    return runtime.gateway.dispatch(
        "tsk_1", capability, args, target=str(args.get("path", "")) or None
    )


def test_write_then_undo_restores_original(runtime_with_backup: ResidentRuntime, tmp_path: Path):
    runtime = runtime_with_backup
    target = tmp_path / "work" / "notes.txt"
    target.parent.mkdir()
    target.write_text("original", encoding="utf-8")

    dispatch = _dispatch(runtime, "file.write", {"path": str(target), "content": "changed"})
    assert dispatch.success, dispatch.evidence
    assert target.read_text(encoding="utf-8") == "changed"
    with UnitOfWork(runtime.db_path) as uow:
        record = uow.read_action(dispatch.record_id)
    assert record is not None and record.snapshot_id

    result = undo_action(runtime.db_path, runtime.snapshots, dispatch.record_id)
    assert result.undone is True
    assert result.method == "restore_snapshot"
    assert target.read_text(encoding="utf-8") == "original"
    assert result.safety_snapshot_id  # the undo is itself undoable


def test_create_then_undo_removes_file(runtime_with_backup: ResidentRuntime, tmp_path: Path):
    runtime = runtime_with_backup
    target = tmp_path / "created.txt"
    dispatch = _dispatch(runtime, "file.write", {"path": str(target), "content": "new"})
    assert dispatch.success
    assert target.exists()

    result = undo_action(runtime.db_path, runtime.snapshots, dispatch.record_id)
    assert result.undone is True
    assert result.method == "remove_created"
    assert not target.exists()


def test_undo_refuses_after_external_change(runtime_with_backup: ResidentRuntime, tmp_path: Path):
    runtime = runtime_with_backup
    target = tmp_path / "notes.txt"
    target.write_text("original", encoding="utf-8")
    dispatch = _dispatch(runtime, "file.write", {"path": str(target), "content": "changed"})
    assert dispatch.success

    target.write_text("user edited later", encoding="utf-8")
    result = undo_action(runtime.db_path, runtime.snapshots, dispatch.record_id)
    assert result.undone is False
    assert result.method == "refused"
    assert target.read_text(encoding="utf-8") == "user edited later"


def test_delete_then_undo_restores(runtime_with_backup: ResidentRuntime, tmp_path: Path):
    runtime = runtime_with_backup
    target = tmp_path / "victim.txt"
    target.write_text("keep me", encoding="utf-8")
    dispatch = _dispatch(runtime, "file.delete", {"path": str(target)})
    assert dispatch.success
    assert not target.exists()

    result = undo_action(runtime.db_path, runtime.snapshots, dispatch.record_id)
    assert result.undone is True
    assert target.read_text(encoding="utf-8") == "keep me"


def test_no_write_without_restore_drill(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    db = tmp_path / "no-drill.db"
    migrate(db)
    runtime = ResidentRuntime(OrionConfig(), db, tmp_path / "stop.json", pipe_name="unused")
    assert runtime.safety_level == SafetyLevel.STOP_SECURED_PIPE
    assert "file.write" in runtime.registry.refused
    with pytest.raises(KeyError, match="Unknown capability"):
        runtime.gateway.dispatch(
            "tsk_1", "file.write", {"path": str(tmp_path / "x.txt"), "content": "x"}
        )
