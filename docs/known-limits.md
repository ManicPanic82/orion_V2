# Known limits (current state)

Consolidated record of the limits carried by the project, with the reason and
the evidence location. Two are deliberate decisions that must not be reversed
without new measurements; two are environment items.

| Limit | Kind | Reason | Evidence |
|---|---|---|---|
| No embedding-based retrieval | **Decision** | FTS5 retrieval passed its eval at recall@3 = 1.0, so ADR-018's "embeddings only on demonstrated failure" condition is not met. | `phase6/gate-results.json` (`fts5_retrieval_no_embeddings`), `tests/eval/test_memory_retrieval.py` |
| No specialist model enabled | **Measured decision** | The 2B was measured on J1–J3 (33% / 0% / 67%) against the 4B's 100% / 96.7% / 100%; the router rejects it with a negative gain, so no switch is justified. | `phase7/results/routing-evidence.json`, `phase5/results/job-eval-qwen35-2b.json`, `tests/unit/test_routing.py` |
| No GTX 980 compute | **Decision** | The 980 is display-only; VRAM is never pooled and the router is pinned to one model. | `phase7/gate-results.json` (`optional_second_instance_980`), Phase 0 GPU evidence |
| Hostile-repo E2E not run | **Environment** | The drill is fully built (`tests/e2e/test_hostile_repos.py` + hostile fixtures: hang, flood, spawn, escape) and refuses to run on the host by construction; execution needs a disposable VM (`ORION_DISPOSABLE_VM=1`). The containment mechanisms it exercises are separately proven with benign equivalents (timeout tree kill, bounded output, job tree kill). | `phase5/gate-results.json` (`hostile_repo_recovery` → `HARNESS_READY_VM_REQUIRED`), `tests/e2e/test_hostile_repos.py` |
| Capability eval repeats | **CLOSED** | The 5-repeat run completed on a free GPU: 250/250 correct and argument-valid (100%), all 50 cases at 5/5. The earlier 48/50 was 1-repeat sampling noise. | `phase3/results/capability-eval-50-x5.json` |

Notes:

- The coding-job eval (J1–J5) already ran 10 runs per example (150 runs): J1–J3 supported, J4/J5 Experimental (`phase5/results/job-eval.json`).
- None of these limits blocks the R1/R2 gate records, which are `PASSED`; they bound what was *measured*, not what is claimed.
