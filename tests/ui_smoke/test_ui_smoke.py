"""UI smoke test — MainWindow constructs offscreen (Phase 1: Activity/Settings)."""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

from orion.ui.resident_client import ResidentState

pytestmark = pytest.mark.ui_smoke


@pytest.fixture(scope="module")
def app():
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication

    application = QApplication.instance() or QApplication([])
    yield application


def _connected_state(seq: int = 1) -> ResidentState:
    return ResidentState(
        connected=True,
        status={
            "pid": 123,
            "paused": False,
            "stopped": False,
            "sqlite_version": "3.55.0",
            "uptime_s": 1.5,
        },
        events=[{"seq": seq, "event_type": "JobSucceeded", "created_at": "t"}],
        last_seq=seq,
    )


def test_main_window_constructs_offscreen(app) -> None:
    from orion.ui.app import MainWindow

    window = MainWindow()
    try:
        assert window.windowTitle() == "Orion"
        # RULE-B: Phase 6 shell exposes Chat + Activity + Memory + Settings.
        assert window._stack.count() == 4
    finally:
        window.close()
        app.processEvents()


def test_window_renders_disconnected_and_connected(app) -> None:
    from orion.ui.app import MainWindow

    window = MainWindow()
    try:
        window.apply_state(ResidentState(connected=False))
        assert "not connected" in window._resident_status.text()

        window.apply_state(_connected_state())
        assert "connected" in window._resident_status.text()
        assert window._activity._events.count() == 1
    finally:
        window.close()
        app.processEvents()


def test_activity_list_is_bounded(app) -> None:
    from orion.ui.activity import MAX_ACTIVITY_ROWS
    from orion.ui.app import MainWindow

    window = MainWindow()
    try:
        for seq in range(1, MAX_ACTIVITY_ROWS + 11):
            window.apply_state(_connected_state(seq))
        assert window._activity._events.count() == MAX_ACTIVITY_ROWS
    finally:
        window.close()
        app.processEvents()


def test_settings_summary_renders(app) -> None:
    from orion.ui.app import MainWindow, settings_summary

    window = MainWindow()
    try:
        window.set_settings_text(settings_summary())
        assert "Model:" in window._settings_label.text()
    finally:
        window.close()
        app.processEvents()


def test_tray_builder_is_safe_when_tray_unavailable(app) -> None:
    from orion.ui.app import MainWindow, build_tray

    window = MainWindow()
    try:
        tray = build_tray(window)  # None offscreen; must never raise
        window.set_tray(tray)
        if tray is not None:
            assert tray.contextMenu() is not None
    finally:
        window._allow_close = True
        window.close()
        app.processEvents()


def test_tray_menu_wires_actions(app, monkeypatch) -> None:
    from orion.ui import app as ui_app

    calls: list[str] = []
    monkeypatch.setattr(ui_app, "send_op", lambda op, *a, **k: calls.append(op))
    window = ui_app.MainWindow()
    try:
        menu = ui_app.build_tray_menu(window)
        labels = [action.text() for action in menu.actions()]
        assert labels == ["Open Orion", "Pause", "Resume", "Stop", "Quit Orion UI"]
        for label in ("Pause", "Resume", "Stop"):
            next(a for a in menu.actions() if a.text() == label).trigger()
        assert calls == ["pause", "resume", "stop"]
    finally:
        window._allow_close = True
        window.close()
        app.processEvents()


def test_close_hides_to_tray_instead_of_quitting(app) -> None:
    from orion.ui.app import MainWindow

    window = MainWindow()
    window.set_tray(object())  # any tray presence changes close semantics
    window.show()
    try:
        assert window.close() is False  # closeEvent ignored, window hidden
        assert not window.isVisible()
        window._allow_close = True
        assert window.close() is True
    finally:
        app.processEvents()


class _FakeChatClient:
    def __init__(self, pipe_name=None) -> None:
        self.state = "running"
        self.conversation_id = None
        self.error = None
        self._batches = [["Hel", "lo"], [" world"]]

    def start(self, message, conversation_id=None) -> bool:
        return True

    def poll(self):
        if self._batches:
            return self._batches.pop(0)
        self.state = "done"
        self.conversation_id = "cnv_test"
        return []

    def cancel(self) -> None:
        self.state = "cancelled"


def test_chat_page_streams_chunks_offscreen(app, monkeypatch) -> None:
    from orion.ui import chat as chat_module

    monkeypatch.setattr(chat_module, "ChatClient", _FakeChatClient)
    page = chat_module.ChatPage("orion-test-pipe")
    try:
        page._input.setText("hello")
        page.send_message()
        assert page._client is not None
        page.poll()
        page.poll()
        page.poll()
        assert "Hello world" in page._transcript.toPlainText()
        assert page._client is None
        assert page._send.isEnabled()
    finally:
        page.deleteLater()
        app.processEvents()


def test_activity_detail_shows_and_adds_project_notes(app, monkeypatch) -> None:
    from orion.ui import activity as activity_module

    calls: list[dict] = []

    def fake_send_op(op, pipe_name=None, timeout_s=2.0, **fields):
        calls.append({"op": op, **fields})
        if op == "notes_list":
            return {
                "op": "notes",
                "ok": True,
                "notes": [
                    {
                        "id": "n1",
                        "aggregate_id": "obj_1",
                        "content": "existing note",
                        "author": "user",
                        "created_at": "t",
                        "updated_at": "t",
                    }
                ],
            }
        return {"op": "note", "ok": True, "note": {"id": "n2", "content": fields.get("content")}}

    monkeypatch.setattr(activity_module, "send_op", fake_send_op)
    page = activity_module.ActivityPage("orion-test-pipe")
    try:
        page.append_events(
            [
                {
                    "seq": 1,
                    "event_type": "ObjectiveCreated",
                    "aggregate_id": "obj_1",
                    "created_at": "t",
                    "payload": {"intent": "demo"},
                }
            ]
        )
        page._events.setCurrentRow(0)  # triggers the detail + notes refresh
        assert "existing note" in page._notes.toPlainText()
        page._note_input.setText("my note")
        page.add_note()
        assert {"op": "notes_add", "objective_id": "obj_1", "content": "my note"} in calls
    finally:
        page.deleteLater()
        app.processEvents()


def test_away_summary_renders(app) -> None:
    from orion.ui.app import MainWindow

    window = MainWindow()
    try:
        assert window._activity.away_summary_text() == ""
        window.show_away_summary(3)
        assert window._activity.away_summary_text() == "While you were away: 3 new activity events"
        window.show_away_summary(1)
        assert "1 new activity event" in window._activity.away_summary_text()
    finally:
        window._allow_close = True
        window.close()
        app.processEvents()


def test_memory_page_shows_provenance_and_controls(app, monkeypatch) -> None:
    from orion.ui import memory as memory_module

    calls: list[dict] = []
    inferred = {
        "id": "mem_1",
        "kind": "semantic",
        "content": "user prefers dark mode",
        "source": "host",
        "confidence": 0.6,
        "scope": None,
        "created_at": "t",
        "last_confirmed_at": None,
        "contradiction_ids": ["mem_2"],
        "suppression_level": "none",
    }

    def fake_send_op(op, pipe_name=None, timeout_s=2.0, **fields):
        calls.append({"op": op, **fields})
        if fields.get("action") == "list":
            return {"op": "memory", "ok": True, "entries": [inferred]}
        if fields.get("action") == "export":
            return {"op": "memory", "ok": True, "records": [inferred]}
        return {"op": "memory", "ok": True}

    monkeypatch.setattr(memory_module, "send_op", fake_send_op)
    page = memory_module.MemoryPage("orion-test-pipe")
    try:
        assert page._list.count() == 1
        text = page._list.item(0).text()
        assert "~ Unconfirmed" in text
        assert "contradiction" in text
        assert "source=host" in text
        page._list.setCurrentRow(0)
        page.confirm_selected()
        assert {"op": "memory", "action": "confirm", "id": "mem_1"} in calls
    finally:
        page.deleteLater()
        app.processEvents()


def test_memory_retention_calls_the_resident(app, monkeypatch) -> None:
    from orion.ui import memory as memory_module

    calls: list[dict] = []

    def fake_send_op(op, pipe_name=None, timeout_s=2.0, **fields):
        calls.append({"op": op, **fields})
        if fields.get("action") == "retention":
            return {"op": "memory", "ok": True, "removed": 2}
        return {"op": "memory", "ok": True, "entries": []}

    monkeypatch.setattr(memory_module, "send_op", fake_send_op)
    page = memory_module.MemoryPage("orion-test-pipe")
    try:
        response = page.apply_retention(keep_days=30)
        assert response["removed"] == 2
        assert {"op": "memory", "action": "retention", "keep_days": 30} in calls
        assert "removed 2" in page._status.text()
    finally:
        page.deleteLater()
        app.processEvents()
