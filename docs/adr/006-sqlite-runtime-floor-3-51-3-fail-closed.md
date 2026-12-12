# ADR-006: SQLite runtime floor: >= 3.51.3, fail closed

**Status:** Accepted (default)  
**Date:** 2026-12-12 (stub created during Phase 0 scaffolding; full rationale in PLAN.md §8)

## Decision

WAL-reset corruption fix (2026-03-13). Asserted at bootstrap/health/CI/packaging via require_sqlite_version(); below the floor the resident refuses to write action records. Host stock runtimes (3.45.1 / 3.49.1) are below the floor, so packaging bundles a verified DLL. See ADR-028.

## Consequences

See PLAN.md §8 (risks and ADR register) and the phase gate evidence in `phase0/gate-results.json`. This stub records the decision and its default; amend with evidence links as spikes complete.
