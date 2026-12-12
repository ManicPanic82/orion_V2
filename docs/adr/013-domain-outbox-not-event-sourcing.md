# ADR-013: Domain: outbox, not event sourcing

**Status:** Proposed  
**Date:** 2026-12-12 (stub created during Phase 0 scaffolding; full rationale in PLAN.md §8)

## Decision

Current-state tables are authoritative; events are an append-only outbox committed in the same transaction (UnitOfWork). No full event-sourced rebuild.

## Consequences

See PLAN.md §8 (risks and ADR register) and the phase gate evidence in `phase0/gate-results.json`. This stub records the decision and its default; amend with evidence links as spikes complete.
