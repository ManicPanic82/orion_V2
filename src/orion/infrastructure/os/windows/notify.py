"""Windows notifications — sent by the RESIDENT (work with UI closed).

Three cases only: done, stuck, needs you. Activating opens the objective.
Never contains secrets or file contents. Phase 1 delivers them as durable
events (the UI and future WinRT toasts are sinks); the resident is the
source, so closing the UI never loses a notification.
"""

from __future__ import annotations

import logging
from collections.abc import Callable

logger = logging.getLogger("orion.os.notify")

NOTIFY_DONE = "done"
NOTIFY_STUCK = "stuck"
NOTIFY_NEEDS_YOU = "needs_you"

KINDS = (NOTIFY_DONE, NOTIFY_STUCK, NOTIFY_NEEDS_YOU)


class Notification:
    def __init__(
        self,
        kind: str,
        objective_id: str | None = None,
        title: str = "",
        body: str = "",
        actionable: bool = False,
    ) -> None:
        if kind not in KINDS:
            raise ValueError(f"Invalid notification kind: {kind}")
        self.kind = kind
        self.objective_id = objective_id
        self.title = title
        self.body = body
        self.actionable = actionable

    def to_payload(self) -> dict[str, object]:
        return {
            "kind": self.kind,
            "objective_id": self.objective_id,
            "title": self.title,
            "body": self.body,
            "actionable": self.actionable,
        }


class Notifier:
    """Delivers resident notifications to its sinks (events; toasts later)."""

    def __init__(self, sink: Callable[[Notification], None] | None = None) -> None:
        self._sink = sink

    def send(self, n: Notification) -> None:
        logger.info("notification kind=%s objective=%s title=%r", n.kind, n.objective_id, n.title)
        if self._sink is not None:
            self._sink(n)
