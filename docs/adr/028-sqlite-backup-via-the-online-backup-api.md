# ADR-028: SQLite backup via the online backup API

**Status:** Proposed  
**Date:** 2026-12-12 (stub created during Phase 0 scaffolding; full rationale in PLAN.md §8)

## Decision

Backups use sqlite3 Connection.backup() against the live WAL database (never file copy of a live DB), verified with integrity_check + SHA-256 sidecar, retention daily x7 / weekly x4 / monthly x12. Companion to ADR-006.

## Consequences

See PLAN.md §8 (risks and ADR register) and the phase gate evidence in `phase0/gate-results.json`. This stub records the decision and its default; amend with evidence links as spikes complete.
