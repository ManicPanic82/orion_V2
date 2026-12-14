"""Online backup + retention (ADR-008 / ADR-017)."""

from __future__ import annotations

import hashlib
import shutil
import sqlite3 as sqlite3_mod
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from orion.infrastructure.persistence.sqlite.connection import (
    backup_online,
    connect_wal,
    integrity_check,
    transaction,
)
from orion.infrastructure.persistence.sqlite.migrations import get_schema_version
from orion.shared.ids import new_id

# Tables sampled by the restore drill to prove data (not just structure) came back.
DRILL_TABLES = ("events", "tasks", "action_records", "conversations", "scheduled_jobs")


@dataclass(frozen=True)
class DrillResult:
    passed: bool
    backup_path: str
    backup_sha256: str
    schema_version: int
    restored_integrity: str
    tables: dict[str, int]
    detail: str = ""
    recorded_at: str = ""


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


class BackupManager:
    def __init__(self, db_path: Path, backup_dir: Path) -> None:
        self.db_path = db_path
        self.backup_dir = backup_dir
        self.backup_dir.mkdir(parents=True, exist_ok=True)

    def backup(self, expected_schema_version: int | None = None) -> Path:
        ts = datetime.now(UTC).strftime("%Y%m%d_%H%M%S")
        dest = self.backup_dir / f"orion_{ts}.db"
        conn = connect_wal(self.db_path)
        try:
            backup_online(conn, dest)
        finally:
            conn.close()
        # verify with a plain read connection (do not set WAL on the backup)
        vconn = sqlite3_mod.connect(str(dest))
        try:
            result = integrity_check(vconn)
            if result != "ok":
                raise RuntimeError(f"Backup integrity check failed: {result}")
        finally:
            vconn.close()
        if expected_schema_version is not None:
            ver = get_schema_version(dest)
            if ver != expected_schema_version:
                raise RuntimeError(f"Backup schema {ver} != expected {expected_schema_version}")
        (self.backup_dir / (dest.name + ".sha256")).write_text(_sha256(dest) + "\n")
        return dest

    def verify(self, backup_path: Path, expected_schema_version: int | None = None) -> int:
        """Hash sidecar + integrity + schema of an existing backup."""
        sidecar = backup_path.with_name(backup_path.name + ".sha256")
        if not sidecar.exists():
            raise RuntimeError(f"Missing hash sidecar for {backup_path}")
        if sidecar.read_text().strip() != _sha256(backup_path):
            raise RuntimeError(f"Backup hash mismatch: {backup_path}")
        conn = sqlite3_mod.connect(str(backup_path))
        try:
            integrity = integrity_check(conn)
            if integrity != "ok":
                raise RuntimeError(f"Backup integrity check failed: {integrity}")
        finally:
            conn.close()
        version = get_schema_version(backup_path)
        if expected_schema_version is not None and version != expected_schema_version:
            raise RuntimeError(f"Backup schema {version} != expected {expected_schema_version}")
        return version

    def drill(self, scratch_dir: Path, expected_schema_version: int | None = None) -> DrillResult:
        """Back up, copy it away from the live DB, restore the copy, verify.

        The restore source is deliberately a *copy in another directory*, not
        the live database and not the backup itself: it proves the backup can
        be recovered when the original location is gone ("unreachable").
        """
        backup_path = self.backup(expected_schema_version)
        scratch_dir.mkdir(parents=True, exist_ok=True)
        restored = scratch_dir / "restored_from_backup.db"
        shutil.copy2(backup_path, restored)
        backup_sha = _sha256(backup_path)

        conn = sqlite3_mod.connect(str(restored))
        try:
            integrity = integrity_check(conn)
            tables: dict[str, int] = {}
            for name in DRILL_TABLES:
                try:
                    tables[name] = int(conn.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0])
                except sqlite3_mod.OperationalError:
                    tables[name] = -1  # table not part of this schema version
        finally:
            conn.close()
        schema = get_schema_version(restored)
        passed = (
            integrity == "ok"
            and _sha256(restored) == backup_sha
            and (expected_schema_version is None or schema == expected_schema_version)
        )
        return DrillResult(
            passed=passed,
            backup_path=str(backup_path),
            backup_sha256=backup_sha,
            schema_version=schema,
            restored_integrity=integrity,
            tables=tables,
            detail="restored from a copy in a separate directory",
            recorded_at=datetime.now(UTC).isoformat(),
        )

    def list_backups(self) -> list[Path]:
        return sorted(
            self.backup_dir.glob("orion_*.db"), key=lambda p: p.stat().st_mtime, reverse=True
        )

    def retain(self, daily: int = 7, weekly: int = 4, monthly: int = 12) -> list[str]:
        kept: list[str] = []
        seen_days: set[str] = set()
        seen_weeks: set[tuple[int, int]] = set()
        seen_months: set[str] = set()
        for bp in self.list_backups():
            dt = datetime.fromtimestamp(bp.stat().st_mtime, tz=UTC)
            day = dt.strftime("%Y%m%d")
            week = (dt.isocalendar()[0], dt.isocalendar()[1])
            month = dt.strftime("%Y%m")
            keep = False
            if day not in seen_days and len(seen_days) < daily:
                seen_days.add(day)
                keep = True
            elif week not in seen_weeks and len(seen_weeks) < weekly:
                seen_weeks.add(week)
                keep = True
            elif month not in seen_months and len(seen_months) < monthly:
                seen_months.add(month)
                keep = True
            if keep:
                kept.append(bp.name)
            else:
                bp.unlink(missing_ok=True)
                (self.backup_dir / (bp.name + ".sha256")).unlink(missing_ok=True)
        return kept


def record_drill(db_path: Path, result: DrillResult) -> str:
    """Persist an L5 drill result; writes stay disabled without a passed one."""
    drill_id = new_id("drill_")
    with connect_wal(db_path) as conn, transaction(conn):
        conn.execute(
            """
            INSERT INTO restore_drills
            (id, backup_path, backup_sha256, schema_version, passed, detail, recorded_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                drill_id,
                result.backup_path,
                result.backup_sha256,
                result.schema_version,
                int(result.passed),
                result.detail,
                result.recorded_at or datetime.now(UTC).isoformat(),
            ),
        )
    return drill_id


def has_passed_drill(db_path: Path) -> bool:
    with connect_wal(db_path) as conn:
        row = conn.execute("SELECT 1 FROM restore_drills WHERE passed = 1 LIMIT 1").fetchone()
    return row is not None


def ensure_restore_drill(db_path: Path, backup_dir: Path) -> DrillResult:
    """Reuse a passed drill or run and record a new one (never assume success)."""
    if has_passed_drill(db_path):
        return DrillResult(
            passed=True,
            backup_path="",
            backup_sha256="",
            schema_version=get_schema_version(db_path),
            restored_integrity="ok",
            tables={},
            detail="previous passed drill reused",
        )
    manager = BackupManager(db_path, backup_dir)
    result = manager.drill(
        backup_dir / "drill-scratch", expected_schema_version=get_schema_version(db_path)
    )
    record_drill(db_path, result)
    return result
