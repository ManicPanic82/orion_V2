# ADR-007: Logging with redaction at the handler

**Status:** Proposed  
**Date:** 2026-12-12 (stub created during Phase 0 scaffolding; full rationale in PLAN.md §8)

## Decision

Structured JSON logs; denylist redaction applied at the handler (file/console/IPC/dumps); hashes and lengths only, never bodies. Secret-marker fields (secret=True) are redacted by key.

## Consequences

See PLAN.md §8 (risks and ADR register) and the phase gate evidence in `phase0/gate-results.json`. This stub records the decision and its default; amend with evidence links as spikes complete.
