# ADR-015: Domain: task state machine (§4.6)

**Status:** Accepted (default)  
**Date:** 2026-12-12 (stub created during Phase 0 scaffolding; full rationale in PLAN.md §8)

## Decision

The §4.6 transition table is reproduced exhaustively in domain/task_machine.py with unit tests. Terminal states are immutable; retry creates a new linked task.

## Consequences

See PLAN.md §8 (risks and ADR register) and the phase gate evidence in `phase0/gate-results.json`. This stub records the decision and its default; amend with evidence links as spikes complete.
