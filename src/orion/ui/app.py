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
        root.addWidget(self._stack, 1)

        rail.currentRowChanged.connect(self._stack.setCurrentIndex)
        rail.setCurrentRow(0)


class Application:
    def run(self) -> int:
        import sys

        app = QApplication(sys.argv)
        app.setApplicationName("Orion")
        app.setOrganizationName("Orion")
        win = MainWindow()
        win.show()
        win.resize(960, 640)
        return app.exec()


def main() -> int:
    return Application().run()


if __name__ == "__main__":
    raise SystemExit(main())
