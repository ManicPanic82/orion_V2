"""Use cases — intent interpretation, planning, running, stopping, recovery.

Orchestrated by the resident's single asyncio loop. All domain transitions go
through domain.task_machine; all world changes go through the ActionGateway.
"""

from __future__ import annotations

from dataclasses import dataclass

from orion.shared.enums import SourceLabel


@dataclass(frozen=True)
class Intent:
    """Interpreted user goal (host-built; model prose is never trusted as fact)."""

    text: str
    attachments: tuple[str, ...] = ()
    source: SourceLabel = SourceLabel.USER


def build_intent(text: str, attachments: tuple[str, ...] = ()) -> Intent:
    return Intent(text=text.strip(), attachments=attachments)
