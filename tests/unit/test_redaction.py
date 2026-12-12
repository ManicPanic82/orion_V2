"""Secret redaction tests — denylist patterns + secret-key markers."""

from __future__ import annotations

import pytest

from orion.infrastructure.observability.redaction import redact, redact_text

pytestmark = pytest.mark.security


def test_redact_text_patterns():
    assert "hunter2" not in redact_text("password=hunter2")
    assert "abc123" not in redact_text("Authorization: Bearer abc123def")
    assert "ghp_" not in redact_text("token ghp_0123456789abcdefghij end")
    assert "<redacted>" in redact_text("api_key: xyz")


def test_redact_dict_secret_keys():
    out = redact({"user": "u", "password": "p", "nested": {"api_token": "t", "ok": 1}})
    assert out == {
        "user": "u",
        "password": "<redacted>",
        "nested": {"api_token": "<redacted>", "ok": 1},
    }


def test_redact_leaves_clean_text_alone():
    assert redact_text("task completed in 42ms") == "task completed in 42ms"
