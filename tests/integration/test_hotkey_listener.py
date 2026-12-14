"""Global Stop hotkey listener: message loop delivers WM_HOTKEY."""

from __future__ import annotations

import threading

import pytest

from orion.infrastructure.os.windows.hotkey import (
    MOD_ALT,
    MOD_CONTROL,
    MOD_NOREPEAT,
    MOD_SHIFT,
    HotkeyListener,
)

pytestmark = pytest.mark.integration


def test_hotkey_listener_invokes_callback():
    pressed = threading.Event()
    listener = HotkeyListener(
        pressed.set,
        modifiers=MOD_CONTROL | MOD_ALT | MOD_SHIFT | MOD_NOREPEAT,
        virtual_key=0x77,  # F8
    )
    if not listener.start():
        pytest.skip("RegisterHotKey unavailable in this session")
    try:
        listener.simulate_press()
        assert pressed.wait(5.0), "callback never fired"
    finally:
        listener.stop()
