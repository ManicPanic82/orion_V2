"""Global hotkey — owned by the SUPERVISOR process (ROADMAP §5.5).

Works when UI is frozen/closed and when resident is hung.
Default: Ctrl+Shift+Alt+S → Stop. Configurable, conflict-detected.
"""

from __future__ import annotations

import ctypes
import logging
import threading
from collections.abc import Callable

import win32api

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


# ──────────────────────────────────────────────────────────────────────
# Stop hotkey listener (Phase 3) - message loop in its own thread
# ──────────────────────────────────────────────────────────────────────

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_NOREPEAT = 0x4000
WM_HOTKEY = 0x0312
WM_QUIT = 0x0012

DEFAULT_MODIFIERS = MOD_CONTROL | MOD_SHIFT | MOD_ALT | MOD_NOREPEAT
DEFAULT_VK = 0x53  # 'S'


class HotkeyListener:
    """Runs a message loop in a thread and calls ``on_press`` on the hotkey."""

    def __init__(
        self,
        on_press: Callable[[], None],
        modifiers: int = DEFAULT_MODIFIERS,
        virtual_key: int = DEFAULT_VK,
        hotkey_id: int = 0x4F52,
    ) -> None:
        self._on_press = on_press
        self._modifiers = modifiers
        self._virtual_key = virtual_key
        self._hotkey_id = hotkey_id
        self._thread: threading.Thread | None = None
        self._thread_id: int | None = None
        self._ready = threading.Event()
        self._registered = False

    @property
    def registered(self) -> bool:
        return self._registered

    @property
    def thread_id(self) -> int | None:
        return self._thread_id

    def start(self, timeout_s: float = 5.0) -> bool:
        self._thread = threading.Thread(target=self._run, name="orion-hotkey", daemon=True)
        self._thread.start()
        self._ready.wait(timeout_s)
        return self._registered

    def _run(self) -> None:
        import ctypes
        import ctypes.wintypes as wt

        user32 = ctypes.windll.user32
        self._thread_id = win32api.GetCurrentThreadId()
        ok = user32.RegisterHotKey(None, self._hotkey_id, self._modifiers, self._virtual_key)
        self._registered = bool(ok)
        self._ready.set()
        if not ok:
            return
        try:
            msg = wt.MSG()
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == WM_HOTKEY and msg.wParam == self._hotkey_id:
                    self._on_press()
        finally:
            user32.UnregisterHotKey(None, self._hotkey_id)

    def stop(self) -> None:
        if self._thread_id is not None:
            win32api.PostThreadMessage(self._thread_id, WM_QUIT, 0, 0)
        if self._thread is not None:
            self._thread.join(timeout=5)
            self._thread = None

    def simulate_press(self) -> None:
        """Post WM_HOTKEY to the loop thread (tests; no real key press)."""
        if self._thread_id is None:
            raise RuntimeError("hotkey listener is not running")
        win32api.PostThreadMessage(self._thread_id, WM_HOTKEY, self._hotkey_id, 0)
