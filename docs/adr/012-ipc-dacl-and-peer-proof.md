# ADR-012: IPC DACL and peer proof

**Status:** Proposed  
**Date:** 2026-12-12 (stub created during Phase 0 scaffolding; full rationale in PLAN.md §8)

## Decision

Pipe DACL allows the logon SID, denies NETWORK. Handshake proves peer PID/exe-path plus a per-install HMAC nonce; mismatch closes with peer_unverified. Companion to ADR-002.

## Consequences

See PLAN.md §8 (risks and ADR register) and the phase gate evidence in `phase0/gate-results.json`. This stub records the decision and its default; amend with evidence links as spikes complete.
