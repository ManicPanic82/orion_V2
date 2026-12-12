# ADR-001: Model artifact, SHA-256 pinning, and GPU UUID

**Status:** Proposed — pending Spike A evidence  
**Date:** 2026-12-12 (stub created during Phase 0 scaffolding; full rationale in PLAN.md §8)

## Decision

Heretic Q4_K_M is pinned by GGUF digest; inference pinned to the GTX 1660 by UUID. The GTX 980 is display-only (driver 560.94 / CC 5.2 cannot compute in Ollama) and VRAM is never pooled. Shard SHA-256s, HF revision, and blob digest are recorded in phase0/gate-results.json.

## Consequences

See PLAN.md §8 (risks and ADR register) and the phase gate evidence in `phase0/gate-results.json`. This stub records the decision and its default; amend with evidence links as spikes complete.
