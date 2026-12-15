"""Memory page - five kinds with provenance, search, correction, deletion.

The UI never opens SQLite: every action is a resident op. Inferences are shown
as "~ Unconfirmed" and contradictions are flagged, never hidden.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from orion.ui.resident_client import send_op


def describe(entry: dict[str, Any]) -> str:
    marker = "~ Unconfirmed" if entry.get("last_confirmed_at") is None else "confirmed"
    contradiction = " ⚠ contradiction" if entry.get("contradiction_ids") else ""
    return (
        f"[{entry.get('kind')}] {entry.get('content')} · "
        f"source={entry.get('source')} · {marker}{contradiction}"
    )


class MemoryPage(QWidget):
    def __init__(self, pipe_name: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._pipe = pipe_name
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        search_row = QHBoxLayout()
        self._search = QLineEdit()
        self._search.setPlaceholderText("Search memory…")
        search_button = QPushButton("Search")
        all_button = QPushButton("All")
        search_row.addWidget(self._search, 1)
        search_row.addWidget(search_button)
        search_row.addWidget(all_button)
        layout.addLayout(search_row)

        self._list = QListWidget()
        layout.addWidget(self._list, 1)

        actions = QHBoxLayout()
        self._confirm = QPushButton("Confirm")
        self._correct = QPushButton("Correct")
        self._delete = QPushButton("Delete")
        self._export = QPushButton("Export")
        self._retention = QPushButton("Retention…")
        for button in (self._confirm, self._correct, self._delete, self._export, self._retention):
            actions.addWidget(button)
        layout.addLayout(actions)
        self._status = QLabel("")
        layout.addWidget(self._status)

        search_button.clicked.connect(lambda: self.refresh(self._search.text()))
        self._search.returnPressed.connect(lambda: self.refresh(self._search.text()))
        all_button.clicked.connect(lambda: self.refresh())
        self._confirm.clicked.connect(self.confirm_selected)
        self._correct.clicked.connect(self.correct_selected)
        self._delete.clicked.connect(self.delete_selected)
        self._export.clicked.connect(self.export)
        self._retention.clicked.connect(self.apply_retention)
        self.refresh()

    # ── data ──────────────────────────────────────────────────────────
    def refresh(self, query: str | None = None) -> None:
        if query and query.strip():
            response = send_op(
                "memory", self._pipe, timeout_s=0.5, action="search", query=query, limit=100
            )
            entries = [hit["entry"] for hit in (response or {}).get("hits", [])]
        else:
            response = send_op("memory", self._pipe, timeout_s=0.5, action="list", limit=100)
            entries = (response or {}).get("entries", [])
        self._list.clear()
        for entry in entries:
            item = QListWidgetItem(describe(entry))
            item.setData(Qt.ItemDataRole.UserRole, entry)
            self._list.addItem(item)
        if not entries:
            self._status.setText("No memories yet." if not query else "No matches.")

    def selected_entry(self) -> dict[str, Any] | None:
        item = self._list.currentItem()
        if not item:  # PySide6 types this non-optional, but it can be None
            return None
        entry: dict[str, Any] | None = item.data(Qt.ItemDataRole.UserRole)
        return entry

    def _op(self, action: str, **fields: Any) -> dict[str, Any] | None:
        response = send_op("memory", self._pipe, timeout_s=1.0, action=action, **fields)
        self.refresh()  # first: refresh may touch the status label
        self._status.setText(
            f"{action}: ok" if response and response.get("ok") else f"{action}: failed"
        )
        result: dict[str, Any] | None = response
        return result

    def confirm_selected(self) -> None:
        entry = self.selected_entry()
        if entry is not None:
            self._op("confirm", id=entry["id"])

    def correct_selected(self) -> None:
        entry = self.selected_entry()
        if entry is None:
            return
        content, ok = QInputDialog.getText(
            self, "Correct memory", "New content:", text=entry["content"]
        )
        if ok and content.strip():
            self._op("correct", id=entry["id"], content=content.strip())

    def delete_selected(self) -> None:
        entry = self.selected_entry()
        if entry is not None:
            self._op("delete", id=entry["id"])

    def apply_retention(self, keep_days: int | None = None) -> dict[str, Any] | None:
        """Delete old UNCONFIRMED records (confirmed ones are always kept)."""
        if keep_days is None:
            keep_days, ok = QInputDialog.getInt(
                self, "Retention", "Delete unconfirmed memories older than (days):", 90, 1, 3650
            )
            if not ok:
                return None
        response = send_op(
            "memory", self._pipe, timeout_s=2.0, action="retention", keep_days=keep_days
        )
        self.refresh()
        self._status.setText(
            f"retention: removed {response.get('removed')} records"
            if response and response.get("ok")
            else "retention: failed"
        )
        return response

    def export(self, path: Path | None = None) -> Path | None:
        response = send_op("memory", self._pipe, timeout_s=2.0, action="export")
        if not response or not response.get("ok"):
            return None
        destination = path or Path.home() / "orion-memory-export.json"
        destination.write_text(json.dumps(response["records"], indent=2), encoding="utf-8")
        self._status.setText(f"exported {len(response['records'])} records to {destination}")
        return destination
