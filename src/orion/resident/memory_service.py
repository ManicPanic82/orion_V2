"""MemoryService - store writes plus contradiction surfacing (ROADMAP §7).

Every remember() first persists the record (with its provenance), then looks
for near-duplicates via FTS5 and asks the consolidator. A contradiction is
marked on BOTH records and returned to the caller so it is surfaced, never
silently merged.
"""

from __future__ import annotations

from typing import Any

from orion.application.cognitive.consolidation import Consolidator, HeuristicConsolidator
from orion.infrastructure.persistence.sqlite.memories import MemoryStore
from orion.shared.enums import MemoryKind, SourceLabel


class MemoryService:
    def __init__(self, store: MemoryStore, consolidator: Consolidator | None = None) -> None:
        self.store = store
        self.consolidator = consolidator or HeuristicConsolidator()

    def remember(
        self,
        content: str,
        kind: MemoryKind,
        source: SourceLabel,
        confidence: float = 1.0,
        scope: str | None = None,
    ) -> dict[str, Any]:
        entry = self.store.add(content, kind, source, confidence, scope)
        contradictions: list[str] = []
        duplicates: list[str] = []
        for hit in self.store.search(content, limit=5):
            if hit.entry.id == entry.id:
                continue
            verdict = self.consolidator.compare(content, hit.entry.content)
            if verdict.relation == "contradiction":
                self.store.mark_contradiction(entry.id, hit.entry.id)
                contradictions.append(hit.entry.id)
            elif verdict.relation == "duplicate":
                duplicates.append(hit.entry.id)
        return {"entry": entry, "contradictions": contradictions, "duplicates": duplicates}
