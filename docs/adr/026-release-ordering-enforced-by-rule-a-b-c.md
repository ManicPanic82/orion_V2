# ADR-026: Release ordering enforced by RULE-A/B/C

**Status:** Accepted (default)  
**Date:** 2026-12-12 (stub created during Phase 0 scaffolding; full rationale in PLAN.md §8)

## Decision

No mutating capability before action records/snapshots/Stop (A); no nav item before its feature (B); no R2/R3 work until R1 passes the §14 demo + Phase 5 criteria (C). Enforced in shared/phase_features.py + CI tests.

## Consequences

See PLAN.md §8 (risks and ADR register) and the phase gate evidence in `phase0/gate-results.json`. This stub records the decision and its default; amend with evidence links as spikes complete.
