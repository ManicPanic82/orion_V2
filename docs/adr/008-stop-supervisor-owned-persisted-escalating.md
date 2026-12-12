# ADR-008: Stop: supervisor-owned, persisted, escalating

**Status:** Proposed  
**Date:** 2026-12-12 (stub created during Phase 0 scaffolding; full rationale in PLAN.md §8)

## Decision

Supervisor owns the Job Object, global hotkey and tray. Sequence: block dispatch, cancel generation, kill worker tree, persist stopped state, record/reconcile. Unresponsive resident is killed after 2 s. Stop reverses NOTHING and survives restart/logon until explicit resume.

## Consequences

See PLAN.md §8 (risks and ADR register) and the phase gate evidence in `phase0/gate-results.json`. This stub records the decision and its default; amend with evidence links as spikes complete.
