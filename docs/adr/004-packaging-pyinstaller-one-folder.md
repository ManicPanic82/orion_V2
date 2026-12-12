# ADR-004: Packaging: PyInstaller one-folder

**Status:** Proposed  
**Date:** 2026-12-12 (stub created during Phase 0 scaffolding; full rationale in PLAN.md §8)

## Decision

dist/Orion/ one-folder with Orion.exe / OrionResident.exe / OrionSupervisor.exe; bundle PySide6 plugins and a verified sqlite3 >= 3.51.3 (ADR-006). Ollama is external, never bundled.

## Consequences

See PLAN.md §8 (risks and ADR register) and the phase gate evidence in `phase0/gate-results.json`. This stub records the decision and its default; amend with evidence links as spikes complete.
