"""Online backup + retention (ADR-008 / ADR-017)."""

from __future__ import annotations

import hashlib
import sqlite3 as sqlite3_mod
from datetime import UTC, datetime
from pathlib import Path

from orion.infrastructure.persistence.sqlite.connection import (
    backup_online,
    connect_wal,
    integrity_check,
)
from orion.infrastructure.persistence.sqlite.migrations import get_schema_version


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
