# Phase 1 — Resident runtime

**Status:** COMPLETE 2026-12-13. Acceptance recorded in `gate-results.json`; measured artifacts in `results/`.

## What Phase 1 delivers

- **Resident runtime** (`src/orion/resident/runtime.py`): one asyncio loop owning the durable scheduler tick, capability worker dispatch (Job-Object-isolated subprocesses, capped by `resources.max_workers`), stay-awake while work runs, low-battery pause, and a thread-safe control plane.
- **Control plane over the DACL pipe**: `status`, `health`, `pause`, `resume`, `stop`, `events` (resync by seq), `notify` (3 kinds), `shutdown`, `ping` behind the HMAC nonce handshake.
- **Durable scheduler** (`scheduled_jobs`, migration 005) and **event journal** (read by seq) with atomic job-completion + outbox event.
- **Crash recovery**: interrupted `running` jobs return to the queue; WAL checkpoint + integrity check verified after a hard kill.
- **UI**: Activity + Settings only; live poll every 1 s with resync from the last applied seq; tray with Open/Pause/Resume/Stop/Quit; window close hides to tray and never stops work.
- **Optional logon start**: `orion-resident --autostart install|remove|status` (schtasks, highest privileges), off by default.

## Evidence

| Artifact | Meaning |
|---|---|
| `gate-results.json` | Per-criterion acceptance with evidence pointers |
| `results/runtime-idle.json` | Packaged resident idle: 0.8% CPU, 45.2 MB RSS, 0 children |

Reproduce:

```powershell
python -m pytest tests -q                                    # all markers present locally
python -m pytest -m resilience -q                            # crash/WAL/integrity drill
python -m PyInstaller packaging/orion.spec --noconfirm
python scripts/verify_packaged_runtime.py
python scripts/phase1_evidence.py                            # idle measurement
```
