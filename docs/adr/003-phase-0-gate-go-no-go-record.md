# ADR-003: Phase 0 gate go/no-go record

**Status:** Accepted — gate currently NOT PASSED  
**Date:** 2026-12-12 (stub created during Phase 0 scaffolding; full rationale in PLAN.md §8)

## Decision

Gate results live in phase0/gate-results.json. Failure changes model/quant/context/scope BEFORE any task engine work. No criterion passes on assertion; each cites evidence or the missing run.

## Consequences

See PLAN.md §8 (risks and ADR register) and the phase gate evidence in `phase0/gate-results.json`. This stub records the decision and its default; amend with evidence links as spikes complete.
