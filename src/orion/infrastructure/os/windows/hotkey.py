"""Global hotkey — owned by the SUPERVISOR process (ROADMAP §5.5).

Works when UI is frozen/closed and when resident is hung.
Default: Ctrl+Shift+Alt+S → Stop. Configurable, conflict-detected.
"""

from __future__ import annotations

import ctypes
import logging

logger = logging.getLogger("orion.os.hotkey")

MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_ALT = 0x0001
VK_S = 0x53
WM_HOTKEY = 0x0312


class GlobalStopHotkey:
    """Registers the Stop hotkey via Win32 RegisterHotKey."""

    def __init__(
        self,
        hotkey_id: int = 0x4F52,
        modifiers: int = MOD_CONTROL | MOD_SHIFT | MOD_ALT,
        virtual_key: int = VK_S,
    ):
        self._id = hotkey_id
        self._modifiers = modifiers
        self._vk = virtual_key
        self._registered = False

    def register(self, hwnd: int = 0) -> bool:
        user32 = ctypes.windll.user32
        ok = user32.RegisterHotKey(hwnd, self._id, self._modifiers, self._vk)
        self._registered = bool(ok)
        if not ok:
            logger.warning("RegisterHotKey failed (conflict?)")
        return self._registered

    def unregister(self, hwnd: int = 0) -> None:
        if self._registered:
            ctypes.windll.user32.UnregisterHotKey(hwnd, self._id)
            self._registered = False

    @property
    def is_registered(self) -> bool:
        return self._registered
