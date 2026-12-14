# Phase 3 — Gateway + vertical slice

**Status:** IN PROGRESS (gate record: `gate-results.json`).

## What Phase 3 delivers

- **Capability registry** (`src/orion/capabilities/registry.py`) enforcing RULE-A at registration.
- **Action Gateway wired end-to-end**: argument schema validation before an intent is persisted, action record + `ActionRecorded` audit event committed in one transaction, snapshot before mutating dispatch, Job-Object workers, no approval/permission gate.
- **Snapshots**: file pre-image store with atomic, hash-verified restore (`src/orion/infrastructure/persistence/sqlite/snapshots.py`).
- **Objective vertical slice** (`src/orion/resident/objective_runner.py`): intent → persisted Objective/Plan/Task/JobBrief → gateway dispatch of `workspace.inspect` → deterministic host verifier recomputing the workspace → final task state + `verification_results`.
- **Supervisor**: owns the resident's Job Object, persists Stop first, bounded cooperative ack (1 s), then terminates the job tree; global Stop hotkey listener (Ctrl+Shift+Alt+S).
- **50-case eval** (`eval_cases/phase3_50_cases.json`).

## Evidence

| Artifact | Meaning |
|---|---|
| `gate-results.json` | Per-criterion acceptance with evidence pointers |
| `results/demo-steps-1-4.json` | Host-checked demo transcript (connect → intent → plan persisted → gateway call visible) |
| `results/capability-eval-50.json` | 50-case eval result |

Reproduce:

```powershell
python -m pytest tests -q
python scripts/phase3_demo.py
python scripts/phase0_spike_b.py --base-url http://127.0.0.1:11435 --models orion-heretic-q4km:latest --cases eval_cases/phase3_50_cases.json --repeats 5 --output phase3/results/capability-eval-50.json
```
