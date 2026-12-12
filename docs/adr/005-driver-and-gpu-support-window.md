# ADR-005: Driver and GPU support window

**Status:** Accepted (default)  
**Date:** 2026-12-12 (stub created during Phase 0 scaffolding; full rationale in PLAN.md §8)

## Decision

Hold driver 58x if both GPUs are fitted; never depend on GTX 980 compute. Driver 560.94 is sufficient for the GTX 1660 (CC 7.5) in Ollama, insufficient for the 980 (CC 5.2, needs 570+).

## Consequences

See PLAN.md §8 (risks and ADR register) and the phase gate evidence in `phase0/gate-results.json`. This stub records the decision and its default; amend with evidence links as spikes complete.
