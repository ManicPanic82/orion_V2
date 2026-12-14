"""Activity page — the accountability timeline with a detail pane.

Events come from the resident's durable journal (polled by the shell). The
detail pane shows one event's payload, its project notes, and lets the user
add a note. No Memory nav exists (RULE-B): notes live with the activity they
annotate.
"""

from __future__ import annotations

import json
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from orion.ui.resident_client import send_op

MAX_ACTIVITY_ROWS = 200


class ActivityPage(QWidget):
    def __init__(self, pipe_name: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._pipe = pipe_name
        self._selected_aggregate: str | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        self._away = QLabel("")
        self._away.setVisible(False)
        root.addWidget(self._away)
        root.addWidget(
            QLabel(
                "When Orion works on something, you'll see it here — with what "
                "it checked and what changed."
            )
        )

        body = QHBoxLayout()
        self._events = QListWidget()
        self._events.currentItemChanged.connect(self._show_detail)
        body.addWidget(self._events, 1)

        detail = QVBoxLayout()
        self._detail = QTextBrowser()
        self._notes = QTextBrowser()
        self._notes.setMaximumHeight(140)
        note_row = QHBoxLayout()
        self._note_input = QLineEdit()
        self._note_input.setPlaceholderText("Add a project note…")
        self._add_note = QPushButton("Add note")
        self._add_note.clicked.connect(self.add_note)
        self._note_input.returnPressed.connect(self.add_note)
        note_row.addWidget(self._note_input, 1)
        note_row.addWidget(self._add_note)
        detail.addWidget(self._detail, 1)
        detail.addWidget(QLabel("Project notes"))
        detail.addWidget(self._notes)
        detail.addLayout(note_row)
        body.addLayout(detail, 1)
        root.addLayout(body, 1)

    # ── events ────────────────────────────────────────────────────────
    def set_away_summary(self, text: str) -> None:
        self._away.setText(text)
        self._away.setVisible(bool(text))

    def away_summary_text(self) -> str:
        return self._away.text()

    def append_events(self, events: list[dict[str, Any]]) -> None:
        for event in events:
            item = QListWidgetItem(f"{event.get('event_type')} · {event.get('created_at', '')}")
            item.setData(Qt.ItemDataRole.UserRole, event)
            self._events.addItem(item)
        while self._events.count() > MAX_ACTIVITY_ROWS:
            self._events.takeItem(0)

    def _show_detail(self, item: QListWidgetItem | None, _previous: Any = None) -> None:
        if item is None:
            return
        event = item.data(Qt.ItemDataRole.UserRole)
        self._selected_aggregate = event.get("aggregate_id")
        self._detail.setPlainText(
            json.dumps(
                {
                    "event": event.get("event_type"),
                    "aggregate": event.get("aggregate_id"),
                    "payload": event.get("payload"),
                },
                indent=2,
            )
        )
        self.refresh_notes()

    # ── project notes ────────────────────────────────────────────────
    def refresh_notes(self) -> None:
        if not self._selected_aggregate:
            self._notes.setPlainText("Select an activity entry to see its notes.")
            return
        response = send_op(
            "notes_list", self._pipe, timeout_s=0.3, objective_id=self._selected_aggregate
        )
        notes = response.get("notes", []) if response and response.get("ok") else []
        if notes:
            self._notes.setPlainText(
                "\n\n".join(
                    f"[{note['created_at']}] {note['author']}: {note['content']}" for note in notes
                )
            )
        else:
            self._notes.setPlainText("(no project notes yet)")

    def add_note(self) -> None:
        content = self._note_input.text().strip()
        if not content or not self._selected_aggregate:
            return
        send_op(
            "notes_add",
            self._pipe,
            timeout_s=0.5,
            objective_id=self._selected_aggregate,
            content=content,
        )
        self._note_input.clear()
        self.refresh_notes()
