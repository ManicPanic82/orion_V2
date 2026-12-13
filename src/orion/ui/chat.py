"""Chat page — poll-based streaming over the resident pipe.

The UI never opens SQLite and never blocks on the model: it starts a turn,
polls for chunks on a Qt timer, and can cancel at any poll boundary.
Conversations are persisted by the resident; this page lists them and
restores history on demand.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from orion.ui.resident_client import ChatClient, send_op

POLL_INTERVAL_MS = 100


class ChatPage(QWidget):
    def __init__(self, pipe_name: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._pipe = pipe_name
        self._client: ChatClient | None = None
        self._conversation_id: str | None = None

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)

        self._conversations = QListWidget()
        self._conversations.setMaximumWidth(220)
        root.addWidget(self._conversations)

        right = QVBoxLayout()
        self._transcript = QTextBrowser()
        self._transcript.setOpenExternalLinks(False)
        right.addWidget(self._transcript, 1)

        row = QHBoxLayout()
        self._input = QLineEdit()
        self._input.setPlaceholderText("Ask Orion…")
        self._send = QPushButton("Send")
        self._cancel = QPushButton("Cancel")
        self._cancel.setEnabled(False)
        row.addWidget(self._input, 1)
        row.addWidget(self._send)
        row.addWidget(self._cancel)
        right.addLayout(row)
        root.addLayout(right, 1)

        self._timer = QTimer(self)
        self._timer.setInterval(POLL_INTERVAL_MS)
        self._timer.timeout.connect(self.poll)

        self._send.clicked.connect(self.send_message)
        self._input.returnPressed.connect(self.send_message)
        self._cancel.clicked.connect(self.cancel_chat)
        self._conversations.itemActivated.connect(self.load_conversation)
        self._conversations.itemClicked.connect(self.load_conversation)

        self.refresh_conversations()

    # ── conversations ─────────────────────────────────────────────────
    def refresh_conversations(self) -> None:
        response = send_op("conversations", self._pipe, timeout_s=0.3)
        self._conversations.blockSignals(True)
        self._conversations.clear()
        if response and response.get("ok"):
            for conversation in response["conversations"]:
                item = QListWidgetItem(conversation["title"] or "(untitled)")
                item.setData(Qt.ItemDataRole.UserRole, conversation["id"])
                self._conversations.addItem(item)
        self._conversations.blockSignals(False)

    def load_conversation(self, item: QListWidgetItem) -> None:
        conversation_id = item.data(Qt.ItemDataRole.UserRole)
        response = send_op("conversation", self._pipe, timeout_s=0.3, id=conversation_id)
        if not response or not response.get("ok"):
            return
        self._conversation_id = conversation_id
        self._transcript.clear()
        for message in response["messages"]:
            prefix = "You" if message["role"] == "user" else "Orion"
            self._transcript.append(f"{prefix}: {message['content']}")

    # ── chat turn ─────────────────────────────────────────────────────
    def send_message(self) -> None:
        text = self._input.text().strip()
        if not text or self._client is not None:
            return
        self._input.clear()
        self._transcript.append(f"You: {text}")
        self._transcript.append("Orion: ")
        client = ChatClient(self._pipe)
        if not client.start(text, self._conversation_id):
            self._transcript.append(f"[error: {client.error}]")
            return
        self._client = client
        self._send.setEnabled(False)
        self._cancel.setEnabled(True)
        self._timer.start()

    def poll(self) -> None:
        client = self._client
        if client is None:
            return
        for chunk in client.poll():
            cursor = self._transcript.textCursor()
            cursor.movePosition(QTextCursor.MoveOperation.End)
            cursor.insertText(chunk)
            self._transcript.setTextCursor(cursor)
        if client.state != "running":
            self._timer.stop()
            self._client = None
            self._send.setEnabled(True)
            self._cancel.setEnabled(False)
            if client.state == "error":
                self._transcript.append(f"\n[error: {client.error}]")
            elif client.state == "cancelled":
                self._transcript.append("\n[cancelled]")
            if client.conversation_id:
                self._conversation_id = client.conversation_id
            self.refresh_conversations()

    def cancel_chat(self) -> None:
        if self._client is not None:
            self._client.cancel()
