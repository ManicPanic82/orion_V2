"""Install-key tests: creator and readers must derive the same key."""

from __future__ import annotations

from pathlib import Path

import pytest

from orion.infrastructure.ipc.handshake import (
    get_or_create_install_key,
    install_key_path,
    proof,
    verify_proof,
)

pytestmark = pytest.mark.unit


def test_install_key_is_stable_across_callers(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    creator = get_or_create_install_key()
    reader = get_or_create_install_key()
    assert creator == reader
    assert len(creator) == 32  # hex text on disk
    assert Path(install_key_path()).exists()


def test_proof_roundtrip(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    key = get_or_create_install_key()
    assert verify_proof("nonce", proof("nonce", key), key)
    assert not verify_proof("nonce", proof("other", key), key)
