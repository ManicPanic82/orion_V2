# ADR-024: Model measurement feeds routing defaults

**Status:** Proposed  
**Date:** 2026-12-12 (stub created during Phase 0 scaffolding; full rationale in PLAN.md §8)

## Decision

Phase 0 sweep (num_ctx x KV x quant) on the 1660 feeds ADR-001/002/028 and records the ModelProfile used for routing. Gate target: >= 8k context, >= 10 tok/s, first token <= 3 s at 2k prompt.

## Consequences

See PLAN.md §8 (risks and ADR register) and the phase gate evidence in `phase0/gate-results.json`. This stub records the decision and its default; amend with evidence links as spikes complete.
