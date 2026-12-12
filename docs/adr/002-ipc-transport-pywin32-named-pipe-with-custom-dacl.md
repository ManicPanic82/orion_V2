# ADR-002: IPC transport: pywin32 named pipe with custom DACL

**Status:** Accepted (default)  
**Date:** 2026-12-12 (stub created during Phase 0 scaffolding; full rationale in PLAN.md §8)

## Decision

Custom-DACL Windows named pipe (pywin32), length-prefixed versioned JSON, handshake + resync-by-sequence. Qt QLocalServer and raw TCP are rejected for the elevated resident (no ACL control). See ADR-012.

## Consequences

See PLAN.md §8 (risks and ADR register) and the phase gate evidence in `phase0/gate-results.json`. This stub records the decision and its default; amend with evidence links as spikes complete.
