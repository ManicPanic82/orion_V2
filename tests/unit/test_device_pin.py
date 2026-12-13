"""Device pin verification: observable GPU residency, never CPU/other GPU."""

from __future__ import annotations

import pytest

from orion.application.ports.model import HealthStatus
from orion.infrastructure.model.device import DeviceStatus, verify_device

pytestmark = pytest.mark.unit

PIN = "GPU-pinned"


class _Provider:
    def __init__(self, health: HealthStatus) -> None:
        self._health = health

    def health(self) -> HealthStatus:
        return self._health

    def name(self) -> str:
        return "stub"

    def inventory(self) -> list:
        return []

    def generate(self, req):
        raise NotImplementedError

    async def cancel(self, request_id: str) -> None:
        return None

    def close(self) -> None:
        return None


@pytest.fixture
def compute(monkeypatch: pytest.MonkeyPatch):
    def set_uuids(value: list[str] | None) -> None:
        monkeypatch.setattr(
            "orion.infrastructure.model.device.nvidia_compute_gpu_uuids", lambda: value
        )

    return set_uuids


def test_gpu_on_pinned_device(monkeypatch: pytest.MonkeyPatch, compute) -> None:
    monkeypatch.delenv("CUDA_VISIBLE_DEVICES", raising=False)
    compute([PIN])
    status = verify_device(
        _Provider(HealthStatus(healthy=True, model_loaded=True, device="gpu")), PIN
    )
    assert isinstance(status, DeviceStatus)
    assert status.pinned is True
    assert status.reason == "ok"


def test_cpu_fallback_is_rejected(compute) -> None:
    compute([PIN])
    status = verify_device(
        _Provider(HealthStatus(healthy=True, model_loaded=True, device="cpu")), PIN
    )
    assert status.pinned is False
    assert "cpu" in status.reason


def test_wrong_compute_gpu_is_rejected(monkeypatch: pytest.MonkeyPatch, compute) -> None:
    monkeypatch.delenv("CUDA_VISIBLE_DEVICES", raising=False)
    compute([PIN, "GPU-other"])
    status = verify_device(
        _Provider(HealthStatus(healthy=True, model_loaded=True, device="gpu")), PIN
    )
    assert status.pinned is False
    assert "GPU-other" in status.reason


def test_env_mismatch_is_rejected(monkeypatch: pytest.MonkeyPatch, compute) -> None:
    monkeypatch.setenv("CUDA_VISIBLE_DEVICES", "GPU-wrong")
    compute([PIN])
    status = verify_device(
        _Provider(HealthStatus(healthy=True, model_loaded=True, device="gpu")), PIN
    )
    assert status.pinned is False
    assert "CUDA_VISIBLE_DEVICES" in status.reason


def test_unreachable_provider(compute) -> None:
    compute(None)
    status = verify_device(_Provider(HealthStatus(healthy=False, error="refused")), PIN)
    assert status.pinned is False
    assert status.loaded_device == "unreachable"
