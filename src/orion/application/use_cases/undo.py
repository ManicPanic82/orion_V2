"""Undo a completed action using its snapshot (ROADMAP §5.4).

Undo is user-initiated and refuses to clobber changes made after the action:
the current target must still match the action's recorded post-hash. The
current state is itself snapshotted before undoing, so an undo is undoable.

Sequence: read the record → (refusal checks) → safety snapshot → restore or
remove → append the audit event. No SQLite write transaction is held while
the snapshot store opens its own connection.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from orion.domain.action import ActionRecord
from orion.domain.models import DomainEvent
from orion.infrastructure.persistence.sqlite.snapshots import SnapshotStore
from orion.infrastructure.persistence.sqlite.uow import UnitOfWork
from orion.shared.enums import ActionStatus, SourceLabel


@dataclass(frozen=True)
class UndoResult:
    action_id: str
    undone: bool
    method: str  # restore_snapshot | remove_created | refused
    detail: str = ""
    safety_snapshot_id: str | None = None


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def undo_action(db_path: Path, snapshots: SnapshotStore, action_id: str) -> UndoResult:
    with UnitOfWork(db_path) as uow:
        record = uow.read_action(action_id)
    if record is None:
        raise KeyError(f"Unknown action: {action_id}")
    if record.status != ActionStatus.SUCCEEDED:
        return UndoResult(action_id, False, "refused", f"status is {record.status.value}")

    target = Path(record.intent.target) if record.intent and record.intent.target else None
    expected_post = (record.evidence.hashes or {}).get("post_sha256") if record.evidence else None
    if (
        target is not None
        and target.exists()
        and expected_post
        and _sha256(target) != expected_post
    ):
        return UndoResult(
            action_id, False, "refused", "target changed after the action; not undoing"
        )

    safety_snapshot = (
        snapshots.snapshot_file(target, aggregate_id=action_id)
        if target is not None and target.exists()
        else None
    )
    if record.snapshot_id:
        restored = snapshots.restore(record.snapshot_id)
        method = "restore_snapshot"
        detail = f"restored {restored}"
    elif target is not None and target.exists():
        target.unlink()
        method = "remove_created"
        detail = f"removed {target}"
    else:
        return UndoResult(action_id, False, "refused", "nothing to undo")

    with UnitOfWork(db_path) as uow, uow.transaction():
        uow.write_events([_event(action_id, method, detail, safety_snapshot)])
    return UndoResult(action_id, True, method, detail, safety_snapshot)


def _event(action_id: str, method: str, detail: str, safety_snapshot: str | None) -> DomainEvent:
    return DomainEvent(
        aggregate_type="action",
        aggregate_id=action_id,
        event_type="ActionUndone",
        payload={
            "action_id": action_id,
            "method": method,
            "detail": detail,
            "safety_snapshot_id": safety_snapshot,
        },
        source=SourceLabel.USER,
        created_at=datetime.now(UTC).isoformat(),
        user_visible=True,
    )


def undoable(record: ActionRecord) -> bool:
    return record.status == ActionStatus.SUCCEEDED and (
        bool(record.snapshot_id) or bool(record.intent and record.intent.target)
    )
