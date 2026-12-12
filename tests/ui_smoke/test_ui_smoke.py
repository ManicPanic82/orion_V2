"""UI smoke test — MainWindow constructs offscreen (Phase 1: Activity/Settings)."""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

pytestmark = pytest.mark.ui_smoke


def test_main_window_constructs_offscreen():
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication

    from orion.ui.app import MainWindow

    app = QApplication.instance() or QApplication([])
    window = MainWindow()
    try:
        assert window.windowTitle() == "Orion"
        # RULE-B: Phase 1 shell exposes Activity + Settings only.
        assert window._stack.count() == 2
    finally:
        window.close()
        app.processEvents()
