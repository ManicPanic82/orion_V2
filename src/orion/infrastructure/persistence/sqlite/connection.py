"""SQLite WAL connection + version guard + online backup.

Single source of truth for the SQLite ≥3.51.3 requirement (WAL-reset
corruption fix, 2026-03-13; PLAN ADR-006/028). ``require_sqlite_version``
fails closed: the resident refuses to write action records on an old
runtime. Packaging must bundle a verified ``sqlite3.dll`` ≥3.51.3 on
hosts whose stock Python ships an older SQLite (observed: 3.45.1 on
Python 3.11.9, 3.49.1 on Python 3.12.10).
"""

from __future__ import annotations

import shutil
import sqlite3 as sqlite3_mod
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from pathlib import Path

MIN_SQLITE_VERSION: tuple[int, int, int] = (3, 51, 3)


class SQLiteVersionError(RuntimeError):
    """Raised when the SQLite runtime is too old (WAL-reset bug)."""


def parse_sqlite_version(version: str) -> tuple[int, int, int]:
    """Parse ``"3.51.3"`` → ``(3, 51, 3)``. Suffixes after patch are ignored."""
    parts = version.strip().split(".")
    if len(parts) < 3:
        raise SQLiteVersionError(f"Unparseable SQLite version: {version!r}")
    parsed: list[int] = []
    for part in parts[:3]:
        digits = "".join(ch for ch in part if ch.isdigit())
        if not digits:
            raise SQLiteVersionError(f"Unparseable SQLite version: {version!r}")
        parsed.append(int(digits))
    return (parsed[0], parsed[1], parsed[2])


def require_sqlite_version(version: str | None = None) -> str:
    """Assert SQLite ≥3.51.3; default reads the linked runtime version."""
    actual = version if version is not None else sqlite3_mod.sqlite_version
    if parse_sqlite_version(actual) < MIN_SQLITE_VERSION:
        minimum = ".".join(str(p) for p in MIN_SQLITE_VERSION)
        raise SQLiteVersionError(
            f"SQLite {actual} is too old — must be >= {minimum} "
            "(WAL-reset corruption fix, 2026-03-13). Refusing to write action records."
        )
    return actual


def connect_wal(db_path: Path) -> sqlite3_mod.Connection:
    """Open a connection with WAL + synchronous=FULL + busy_timeout."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3_mod.connect(str(db_path), timeout=30.0, isolation_level=None)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=FULL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=5000")
    conn.execute("PRAGMA wal_autocheckpoint=1000")
    return conn


@contextmanager
def transaction(conn: sqlite3_mod.Connection) -> Iterator[sqlite3_mod.Connection]:
    """Explicit transaction context: BEGIN IMMEDIATE / COMMIT / ROLLBACK."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
        conn.execute("COMMIT")
    except Exception:
        with suppress(sqlite3_mod.Error):
            conn.execute("ROLLBACK")
        raise


def integrity_check(conn: sqlite3_mod.Connection) -> str:
    """Return PRAGMA integrity_check result — 'ok' expected."""
    row = conn.execute("PRAGMA integrity_check").fetchone()
    return str(row[0]) if row else "no result"


def backup_online(source_conn: sqlite3_mod.Connection, backup_path: Path) -> None:
    """Online backup via ``sqlite3.Connection.backup()`` — correct for live DBs.

    Backup path is created by the caller; checksum is the caller's responsibility.
    """
    backup_path.parent.mkdir(parents=True, exist_ok=True)
    dest = sqlite3_mod.connect(str(backup_path))
    try:
        source_conn.backup(dest)
    finally:
        dest.close()


def restore_backup(backup_path: Path, db_path: Path) -> None:
    """Restore a backup over the live DB path (drill test only)."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(str(backup_path), str(db_path))
