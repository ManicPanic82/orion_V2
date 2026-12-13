# ADR-004: Packaging: PyInstaller one-folder

**Status:** Accepted — one-folder build verified 2026-12-13  
**Date:** 2026-12-12 (stub created during Phase 0 scaffolding; full rationale in PLAN.md §8)

## Decision

dist/Orion/ one-folder with Orion.exe / OrionResident.exe / OrionSupervisor.exe; bundle PySide6 plugins and a verified sqlite3 >= 3.51.3 (ADR-006). Ollama is external, never bundled.

## Evidence (2026-12-13)

`packaging/orion.spec` builds all three executables into one `_internal`; the bundled `sqlite3.dll` is byte-identical to the vendored 3.55.0; the packaged resident bootstraps at SQLite 3.55.0 and serves the pipe; the packaged UI smokes offscreen; the packaged supervisor answers `status`. Reproduce with `python -m PyInstaller packaging/orion.spec --noconfirm` then `python scripts/verify_packaged_runtime.py`; evidence in `phase0/results/spike-c-packaging.json`. Not signed yet (Phase 11).

## Consequences

See PLAN.md §8 (risks and ADR register) and the phase gate evidence in `phase0/gate-results.json`. This stub records the decision and its default; amend with evidence links as spikes complete.
