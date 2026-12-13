"""Config tests: defaults, file merge, ORION_* overrides, validation."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from orion.config import (
    CONFIG_SCHEMA_VERSION,
    IpcSection,
    OrionConfig,
    default_config_path,
    env_overrides,
    load_config,
    resident_pipe_name,
)

pytestmark = pytest.mark.unit


def test_defaults_are_valid_and_match_phase0_evidence():
    config = OrionConfig()
    assert config.schema_version == CONFIG_SCHEMA_VERSION
    assert config.model.num_ctx == 8192
    assert config.model.parallelism == 1
    assert config.model.kv_cache_type == "q8_0"
    assert config.model.digest.startswith("c053dcec")
    assert config.ui.theme == "system"


def test_num_ctx_below_floor_is_rejected():
    with pytest.raises(ValidationError):
        OrionConfig.model_validate({"model": {"num_ctx": 4096}})


def test_parallelism_above_one_is_rejected():
    with pytest.raises(ValidationError):
        OrionConfig.model_validate({"model": {"parallelism": 2}})


def test_unknown_key_fails_loudly(tmp_path: Path):
    path = tmp_path / "config.json"
    # A secret can never be smuggled in: unknown keys are rejected at any level.
    path.write_text(json.dumps({"model": {"api_key": "sk-nope"}}), encoding="utf-8")
    with pytest.raises(ValidationError):
        load_config(path, environ={})


def test_unsupported_schema_version_is_rejected():
    with pytest.raises(ValidationError, match="schema_version"):
        OrionConfig.model_validate({"schema_version": 999})


def test_file_values_merge_over_defaults(tmp_path: Path):
    path = tmp_path / "config.json"
    path.write_text(
        json.dumps({"ipc": {"pipe_name": "orion-custom"}, "ui": {"theme": "dark"}}),
        encoding="utf-8",
    )
    config = load_config(path, environ={})
    assert config.ipc.pipe_name == "orion-custom"
    assert config.ui.theme == "dark"
    assert config.model.num_ctx == 8192  # untouched default


def test_env_overrides_win_over_file(tmp_path: Path):
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"model": {"num_ctx": 16384}}), encoding="utf-8")
    config = load_config(path, environ={"ORION_MODEL__NUM_CTX": "32768"})
    assert config.model.num_ctx == 32768


def test_env_override_is_validated(tmp_path: Path):
    path = tmp_path / "config.json"
    with pytest.raises(ValidationError):
        load_config(path, environ={"ORION_MODEL__NUM_CTX": "4096"})


def test_env_override_requires_section_and_field():
    with pytest.raises(ValueError, match="ORION_<SECTION>__<FIELD>"):
        env_overrides({"ORION_BAD": "1"})


def test_env_values_parse_as_json():
    overrides = env_overrides({"ORION_UI__THEME": '"dark"', "ORION_LOGGING__REDACT": "false"})
    assert overrides == {"ui": {"theme": "dark"}, "logging": {"redact": False}}


def test_default_config_path_uses_localappdata(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert default_config_path() == tmp_path / "Orion" / "config.json"


def test_resident_pipe_name_falls_back_on_bad_config(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    (tmp_path / "Orion").mkdir()
    (tmp_path / "Orion" / "config.json").write_text("{ not json", encoding="utf-8")
    assert resident_pipe_name() == IpcSection().pipe_name
