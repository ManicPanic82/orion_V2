"""Elevation decision: installed mode refuses to start unelevated."""

from __future__ import annotations

import pytest

from orion.infrastructure.os.windows.elevation import check_elevation, is_elevated

pytestmark = pytest.mark.unit


def test_dev_mode_needs_no_elevation():
    status = check_elevation(required=False, elevated=False)
    assert status.ok is True
    assert "development" in status.reason


def test_installed_mode_allows_elevated():
    status = check_elevation(required=True, elevated=True)
    assert status.ok is True
    assert status.reason == "elevated"


def test_installed_mode_refuses_unelevated():
    status = check_elevation(required=True, elevated=False)
    assert status.ok is False
    assert status.required is True
    assert "elevation required" in status.reason


def test_real_token_is_reported_as_boolean():
    # The value depends on the shell; the type and the agreement with the
    # injected path (None reads the real token) are what we can assert.
    value = is_elevated()
    assert isinstance(value, bool)
    assert check_elevation(required=False).elevated is value
