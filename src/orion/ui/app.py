"""Orion UI — PySide6 window. Unelevated. Never opens SQLite.

Phase 1 shell: Activity + Settings ONLY (RULE-B). Chat arrives Phase 2.
The UI polls the resident over the named pipe, resyncs from `last_seq`,
and reconnects automatically; a closed UI never stops resident work.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QMainWindow,
    QMenu,
    QStackedWidget,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from orion.config import load_config, resident_pipe_name
from orion.ui.chat import ChatPage
from orion.ui.resident_client import ResidentMonitor, ResidentState, send_op

MAX_ACTIVITY_ROWS = 200


def build_tray_menu(window: MainWindow) -> QMenu:
    """Tray menu: Open / Pause / Resume / Stop / Quit UI (always constructible)."""
    menu = QMenu()
    actions: list[tuple[str, Any]] = [
        ("Open Orion", window.showNormal),
        ("Pause", lambda: send_op("pause")),
        ("Resume", lambda: send_op("resume")),
        ("Stop", lambda: send_op("stop")),
        ("Quit Orion UI", window.quit_from_tray),
    ]
    for label, handler in actions:
        action = QAction(label, menu)
        action.triggered.connect(handler)
        menu.addAction(action)
    return menu


def build_tray(window: MainWindow) -> QSystemTrayIcon | None:
    """Tray icon with the menu above (None when no system tray exists)."""
    if not QSystemTrayIcon.isSystemTrayAvailable():
        return None
    tray = QSystemTrayIcon(window.windowIcon(), window)
    tray.setToolTip("Orion")
    tray.setContextMenu(build_tray_menu(window))
    tray.activated.connect(
        lambda reason: (
            window.showNormal() if reason == QSystemTrayIcon.ActivationReason.Trigger else None
        )
    )
    tray.show()
    return tray


def settings_summary() -> str:
    """Read-only Settings page content (editing arrives with the settings UI)."""
    try:
        config = load_config()
    except (ValueError, OSError):
        return "Settings unavailable (invalid config.json)"
    return (
        f"Model: {config.model.name}\n"
        f"Context: {config.model.num_ctx} tokens · KV cache: {config.model.kv_cache_type}\n"
        f"Parallel requests: {config.model.parallelism}\n"
        f"Pipe: {config.ipc.pipe_name}\n"
        f"Theme: {config.ui.theme}\n"
        f"Proactive suggestions: {'on' if config.proactive.enabled else 'off'}\n"
        f"Autostart: {'on' if config.runtime.autostart else 'off'}"
    )


class MainWindow(QMainWindow):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Orion")
        central = QWidget(self)
        self.setCentralWidget(central)
        root = QHBoxLayout(central)

        # Nav rail — Chat (Phase 2) + Activity + Settings (RULE-B)
        rail = QListWidget()
        rail.addItem("💬  Chat")
        rail.addItem("◷  Activity")
        rail.addItem("⚙  Settings")
        rail.setMaximumWidth(200)
        root.addWidget(rail)

        # Stacked pages
        self._stack = QStackedWidget()
        self._chat = ChatPage(resident_pipe_name())

        activity_page = QWidget(self)
        activity_layout = QVBoxLayout(activity_page)
        activity_layout.addWidget(
            QLabel(
                "When Orion works on something, you'll see it here — with "
                "what it checked and what changed."
            )
        )
        self._activity_list = QListWidget()
        activity_layout.addWidget(self._activity_list, 1)

        self._settings_label = QLabel("Settings")
        self._settings_label.setWordWrap(True)

        self._stack.addWidget(self._chat)
        self._stack.addWidget(activity_page)
        self._stack.addWidget(self._settings_label)

        rail.currentRowChanged.connect(self._stack.setCurrentIndex)
        rail.setCurrentRow(0)

        # Resident status line (from the DACL pipe).
        self._resident_status = QLabel("Resident: not connected")
        container = QWidget(self)
        layout = QVBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._stack)
        layout.addWidget(self._resident_status)
        root.addWidget(container, 1)

        self._tray: QSystemTrayIcon | None = None
        self._allow_close = False

    def set_tray(self, tray: QSystemTrayIcon | None) -> None:
        self._tray = tray

    def quit_from_tray(self) -> None:
        self._allow_close = True
        app = QApplication.instance()
        if app is not None:
            app.quit()

    def closeEvent(self, event: Any) -> None:
        """Closing the window must never stop resident work."""
        if self._tray is not None and not self._allow_close:
            event.ignore()
            self.hide()
            return
        super().closeEvent(event)

    def set_resident_status(self, text: str) -> None:
        self._resident_status.setText(text)

    def set_settings_text(self, text: str) -> None:
        self._settings_label.setText(text)

    def apply_state(self, state: ResidentState) -> None:
        if not state.connected or state.status is None:
            self._resident_status.setText("Resident: not connected")
            return
        status = state.status
        mode = "paused" if status.get("paused") else "running"
        if status.get("stopped"):
            mode += " · STOPPED"
        self._resident_status.setText(
            f"Resident: connected · {mode} · pid {status.get('pid')} · "
            f"SQLite {status.get('sqlite_version')} · uptime {status.get('uptime_s')}s"
        )
        for event in state.events:
            self._activity_list.addItem(
                f"{event.get('event_type')} · {event.get('created_at', '')}"
            )
        while self._activity_list.count() > MAX_ACTIVITY_ROWS:
            self._activity_list.takeItem(0)


class Application:
    def run(self, argv: list[str] | None = None) -> int:
        import sys

        args = argv if argv is not None else sys.argv
        app = QApplication(args)
        app.setApplicationName("Orion")
        app.setOrganizationName("Orion")
        win = MainWindow()
        win.set_settings_text(settings_summary())
        win.set_tray(build_tray(win))
        win.show()
        win.resize(960, 640)

        monitor = ResidentMonitor()
        from PySide6.QtCore import QTimer

        def poll() -> None:
            win.apply_state(monitor.poll())

        timer = QTimer()
        timer.timeout.connect(poll)
        timer.start(1000)
        poll()

        if "--smoke" in args:
            QTimer.singleShot(500, app.quit)
        return app.exec()


def main() -> int:
    return Application().run()


if __name__ == "__main__":
    raise SystemExit(main())
