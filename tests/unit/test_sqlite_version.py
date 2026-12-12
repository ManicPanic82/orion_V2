"""SQLite version guard tests — injected versions, host-independent."""

from __future__ import annotations

import pytest

from orion.infrastructure.persistence.sqlite.connection import (
    MIN_SQLITE_VERSION,
    SQLiteVersionError,
    parse_sqlite_version,
    require_sqlite_version,
)

pytestmark = pytest.mark.unit


def test_minimum_is_3_51_3():
    assert MIN_SQLITE_VERSION == (3, 51, 3)


def test_parse_versions():
    assert parse_sqlite_version("3.51.3") == (3, 51, 3)
    assert parse_sqlite_version("3.45.1") == (3, 45, 1)
    assert parse_sqlite_version(" 3.52.0 ") == (3, 52, 0)


def test_floor_and_above_pass():
    assert require_sqlite_version("3.51.3") == "3.51.3"
    assert require_sqlite_version("3.52.0") == "3.52.0"
    assert require_sqlite_version("4.0.0") == "4.0.0"


def test_below_floor_fails_closed():
    with pytest.raises(SQLiteVersionError, match="too old"):
        require_sqlite_version("3.45.1")
    with pytest.raises(SQLiteVersionError, match="too old"):
        require_sqlite_version("3.51.2")


def test_garbage_version_rejected():
    with pytest.raises(SQLiteVersionError):
        parse_sqlite_version("not-a-version")
    with pytest.raises(SQLiteVersionError):
        parse_sqlite_version("3.51")
