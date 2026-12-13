"""Orion UI — PySide6 window. Unelevated. Never opens SQLite.

Phase 1 shell: Activity + Settings ONLY (RULE-B). Chat arrives Phase 2.
The UI subscribes over the named pipe and resyncs from `last_applied_seq`.
"""

from __future__ import annotations

from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QMainWindow,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)


class MainWindow(QMainWindow):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Orion")
        central = QWidget(self)
        self.setCentralWidget(central)
        root = QHBoxLayout(central)

        # Nav rail — Activity + Settings only (Phase 1, RULE-B)
        rail = QListWidget()
        rail.addItem("◷  Activity")
        rail.addItem("⚙  Settings")
        rail.setMaximumWidth(200)
        root.addWidget(rail)

        # Stacked pages
        self._stack = QStackedWidget()
        self._activity = QLabel(
            "No activity yet. When Orion works on something, you'll see it "
            "here — with what it checked and what changed."
        )
        self._settings = QLabel("Settings")
        self._stack.addWidget(self._activity)
        self._stack.addWidget(self._settings)

        rail.currentRowChanged.connect(self._stack.setCurrentIndex)
        rail.setCurrentRow(0)

        # Resident status line (Spike C: shown from the DACL pipe).
        self._resident_status = QLabel("Resident: not connected")
        container = QWidget(self)
        layout = QVBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._stack)
        layout.addWidget(self._resident_status)
        root.addWidget(container, 1)

    def set_resident_status(self, text: str) -> None:
        self._resident_status.setText(text)


class Application:
    def run(self, argv: list[str] | None = None) -> int:
        import sys

        args = argv if argv is not None else sys.argv
        app = QApplication(args)
        app.setApplicationName("Orion")
        app.setOrganizationName("Orion")
        win = MainWindow()
        win.show()
        win.resize(960, 640)

        from orion.ui.resident_client import fetch_status

        status = fetch_status()
        if status is not None:
            win.set_resident_status(
                f"Resident: connected (SQLite {status.get('sqlite_version')}, "
                f"schema {status.get('schema_version')}, pid {status.get('pid')})"
            )

        if "--smoke" in args:
            from PySide6.QtCore import QTimer

            QTimer.singleShot(500, app.quit)
        return app.exec()


def main() -> int:
    return Application().run()


if __name__ == "__main__":
    raise SystemExit(main())
