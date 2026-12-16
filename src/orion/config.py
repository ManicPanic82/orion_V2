"""Configuration — Pydantic settings (PLAN §5).

Sources, in increasing priority:

1. defaults in the section models below
2. ``%LOCALAPPDATA%\\Orion\\config.json`` (or an explicit path)
3. ``ORION_*`` environment overrides: ``ORION_<SECTION>__<FIELD>``, e.g.
   ``ORION_MODEL__NUM_CTX=16384`` (values parsed as JSON when possible)

Unknown keys are rejected at every level (``extra="forbid"``), so a typo or
an attempt to put a secret in config fails loudly: secrets belong in
Credential Manager / DPAPI, never here. An unsupported ``schema_version``
is rejected too. Overrides are validated exactly like file values.
"""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

CONFIG_SCHEMA_VERSION = 1
ENV_PREFIX = "ORION_"
APP_DIR_NAME = "Orion"


class _Section(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ModelSection(_Section):
    """Inference settings pinned by ADR-001/024 (Phase 0 evidence)."""

    name: str = "orion-heretic-q4km"
    digest: str = "c053dcec1473e31e361dd93e8cddcdc052b521d7d9f6086e4e6f38b657047b38"
    ollama_host: str = "http://127.0.0.1:11434"
    gpu_uuid: str | None = None  # e.g. GPU-…; set per host (Phase 0 pin)
    num_ctx: int = Field(default=8192, ge=8192)
    parallelism: int = Field(default=1, ge=1, le=1)
    kv_cache_type: Literal["q8_0", "f16"] = "q8_0"
    temperature: float = Field(default=0.0, ge=0.0)


class RuntimeSection(_Section):
    single_instance_mutex: str = "Local\\OrionV2Resident"
    log_level: str = "INFO"
    autostart: bool = False


class ResourcesSection(_Section):
    max_workers: int = Field(default=2, ge=1)
    worker_memory_limit_mb: int = Field(default=2048, ge=256)


class IpcSection(_Section):
    pipe_name: str = "orion-resident"
    handshake_timeout_s: float = Field(default=5.0, gt=0)


class LoggingSection(_Section):
    level: str = "INFO"
    max_bytes: int = Field(default=10 * 1024 * 1024, ge=0)
    backup_count: int = Field(default=5, ge=0)
    redact: bool = True


class BackupSection(_Section):
    enabled: bool = True
    # Off-volume / off-machine directory for backups. Writes stay disabled
    # (safety ladder L4/L5) until this is set and a restore drill passed.
    directory: str | None = None
    daily: int = Field(default=7, ge=0)
    weekly: int = Field(default=4, ge=0)
    monthly: int = Field(default=12, ge=0)


class SecuritySection(_Section):
    pipe_dacl_policy: Literal["system_administrators_user"] = "system_administrators_user"
    source_labels: bool = True
    redaction: bool = True


class ProactiveSection(_Section):
    """Opt-in only: every monitor is off until the user enables a category."""

    enabled: bool = False
    categories: list[str] = Field(default_factory=list)
    max_per_hour: int = Field(default=2, ge=0)
    max_per_day: int = Field(default=10, ge=0)
    dedup_window_s: int = Field(default=3600, ge=0)
    quiet_hours_start: str | None = None  # "22:00"
    quiet_hours_end: str | None = None  # "07:00"


class UiSection(_Section):
    theme: Literal["system", "light", "dark"] = "system"


class OrionConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: int = CONFIG_SCHEMA_VERSION
    runtime: RuntimeSection = Field(default_factory=RuntimeSection)
    model: ModelSection = Field(default_factory=ModelSection)
    resources: ResourcesSection = Field(default_factory=ResourcesSection)
    ipc: IpcSection = Field(default_factory=IpcSection)
    logging: LoggingSection = Field(default_factory=LoggingSection)
    backup: BackupSection = Field(default_factory=BackupSection)
    security: SecuritySection = Field(default_factory=SecuritySection)
    proactive: ProactiveSection = Field(default_factory=ProactiveSection)
    ui: UiSection = Field(default_factory=UiSection)

    @model_validator(mode="after")
    def _supported_schema(self) -> OrionConfig:
        if self.schema_version != CONFIG_SCHEMA_VERSION:
            raise ValueError(
                f"Unsupported config schema_version {self.schema_version}; "
                f"expected {CONFIG_SCHEMA_VERSION}"
            )
        return self


def default_config_path() -> Path:
    base = Path(os.environ.get("LOCALAPPDATA", "."))
    return base / APP_DIR_NAME / "config.json"


def _parse_env_value(raw: str) -> Any:
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return raw


def env_overrides(environ: Mapping[str, str]) -> dict[str, Any]:
    """Turn ``ORION_<SECTION>__<FIELD>`` variables into nested overrides."""
    overrides: dict[str, Any] = {}
    for name, raw in environ.items():
        upper = name.upper()
        if not upper.startswith(ENV_PREFIX):
            continue
        parts = upper[len(ENV_PREFIX) :].lower().split("__")
        if len(parts) != 2 or not all(parts):
            raise ValueError(f"Invalid config override {name!r}; expected ORION_<SECTION>__<FIELD>")
        section, field = parts
        overrides.setdefault(section, {})[field] = _parse_env_value(raw)
    return overrides


def _deep_merge(base: dict[str, Any], override: Mapping[str, Any]) -> dict[str, Any]:
    for key, value in override.items():
        current = base.get(key)
        if isinstance(current, dict) and isinstance(value, Mapping):
            _deep_merge(current, value)
        else:
            base[key] = value
    return base


def load_config(path: Path | None = None, environ: Mapping[str, str] | None = None) -> OrionConfig:
    """Load defaults <- config.json <- ORION_* overrides, validated as one."""
    env = os.environ if environ is None else environ
    data: dict[str, Any] = {}
    config_path = path if path is not None else default_config_path()
    if config_path.exists():
        loaded = json.loads(config_path.read_text(encoding="utf-8"))
        if not isinstance(loaded, dict):
            raise ValueError(f"Config root must be an object: {config_path}")
        data = loaded
    _deep_merge(data, env_overrides(env))
    return OrionConfig.model_validate(data)


def resident_pipe_name() -> str:
    """Pipe name for UI clients; falls back to the default on a bad config.

    The resident validates config at startup and fails loudly; the UI only
    needs a best-effort name so it can show 'not connected'.
    """
    try:
        return load_config().ipc.pipe_name
    except (ValueError, OSError, json.JSONDecodeError):
        return IpcSection().pipe_name
