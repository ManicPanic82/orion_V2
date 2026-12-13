# ADR-002: IPC transport: pywin32 named pipe with custom DACL

**Status:** Accepted — implemented and tested 2026-12-13  
**Date:** 2026-12-12 (stub created during Phase 0 scaffolding; full rationale in PLAN.md §8)

## Decision

Custom-DACL Windows named pipe (pywin32), length-prefixed versioned JSON, handshake + resync-by-sequence. Qt QLocalServer and raw TCP are rejected for the elevated resident (no ACL control). See ADR-012.

## Evidence (2026-12-13)

`src/orion/infrastructure/ipc/pipe.py` creates the pipe with SDDL `D:(A;;GA;;;SY)(A;;GA;;;BA)(A;;GA;;;<user SID>)` and `PIPE_REJECT_REMOTE_CLIENTS`. Read-back DACL = exactly those three ACEs; a token restricted to Everyone is denied; SMB clients (`\\localhost\IPC$`, `\\127.0.0.1\IPC$`) are denied ERROR_ACCESS_DENIED; a normal client connects (`tests/security/test_pipe_dacl.py`). HMAC nonce handshake in `src/orion/resident/service.py`; the packaged resident served the pipe end to end (`phase0/results/spike-c-packaging.json`).

## Consequences

See PLAN.md §8 (risks and ADR register) and the phase gate evidence in `phase0/gate-results.json`. This stub records the decision and its default; amend with evidence links as spikes complete.
