"""Stay-awake request — resident asks Windows to stay awake while work runs.

Never keeps the display on; released as soon as work stops or blocks.
On low battery, pause + checkpoint instead (caller checks is_low_battery).
"""

from __future__ import annotations

import ctypes

ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001


class _SystemPowerStatus(ctypes.Structure):
    _fields_ = [
        ("ACLineStatus", ctypes.c_ubyte),
        ("BatteryFlag", ctypes.c_ubyte),
        ("BatteryLifePercent", ctypes.c_ubyte),
        ("SystemStatusFlag", ctypes.c_ubyte),
        ("BatteryLifeTime", ctypes.c_ulong),
        ("BatteryFullLifeTime", ctypes.c_ulong),
    ]


_kernel32 = ctypes.windll.kernel32
_kernel32.SetThreadExecutionState.restype = ctypes.c_uint32
_kernel32.SetThreadExecutionState.argtypes = [ctypes.c_uint32]
_kernel32.GetSystemPowerStatus.restype = ctypes.c_int
_kernel32.GetSystemPowerStatus.argtypes = [ctypes.POINTER(_SystemPowerStatus)]


class StayAwake:
    def __init__(self) -> None:
        self._active = False

    def request(self) -> None:
        if self._active:
            return
        _kernel32.SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)
        self._active = True

    def release(self) -> None:
        if not self._active:
            return
        _kernel32.SetThreadExecutionState(ES_CONTINUOUS)
        self._active = False

    @property
    def is_active(self) -> bool:
        return self._active


def is_low_battery(threshold_percent: int = 20) -> bool:
    """True when on battery and below threshold — caller pauses + checkpoints."""
    status = _SystemPowerStatus()
    if _kernel32.GetSystemPowerStatus(ctypes.byref(status)) == 0:
        return False
    on_ac = status.ACLineStatus != 0
    percent = int(status.BatteryLifePercent)
    # 255 = unknown; treat unknown as not-low so we never pause on bad data.
    return not on_ac and percent != 255 and percent <= threshold_percent
