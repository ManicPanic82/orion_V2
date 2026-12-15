# R1 release record (phases 0–5, local cut)

**Status:** R1 cut ready locally, 2026-12-15. Not published, unsigned, no installer.
**Licence:** none granted (ADR-011, owner decision 2026-12-15) — proprietary, all rights reserved.

## Support matrix (measured, `phase5/results/job-eval.json`)

| Job | Result | Label |
|---|---|---|
| J1 Explain | 30/30 (100%) | supported |
| J2 Health check | 29/30 (96.7%) | supported |
| J3 Test triage | 30/30 (100%) | supported |
| J4 Small fix | 0/30 | **Experimental** |
| J5 Add tests | 0/30 | **Experimental** |

150 real runs on the pinned GTX 1660 with `orion-heretic-q4km`. A pass requires the host verifier to agree (real symbols/lines, JUnit-consistent exit codes, unweakened tests, mutation detection), so there are no false success claims. J1–J3 ≥ 80% satisfies the PLAN's "J1–J3 supported ⇒ R1 ships".

Other measured gates: §14 demo 10/10 (`phase4/results/demo-runs.json`), 50-case capability eval 48/50 (`phase3/results/capability-eval-50.json`), 271 tests, packaged-runtime verification passing.

## Phase 11 hardening mini-gate (R1)

| Gate | Result | Evidence |
|---|---|---|
| Packaging smoke outside the dev env | PASS | `scripts/verify_packaged_runtime.py` (one-folder, SQLite 3.55.0, DACL pipe, UI smoke, supervisor) |
| Backup/restore check | PASS | restore-drill gate before any write (`phase4/gate-results.json`, `tests/integration/test_backup_drill.py`) |
| Stop + Undo smoke | PASS | supervisor Stop < 2 s on a hung resident; Undo restore/refusal tests |
| Secret-leak log scan | PASS | 289 tracked files, 0 secret-like literals, install key not leaked |
| Honest status labels | PASS | J4/J5 labelled Experimental above |
| SQLite version assertion | PASS | bootstrap fails closed below 3.51.3; packaged runtime 3.55.0 |

## Known limits / not done

- Unsigned binaries; no installer. The one-folder build is `asInvoker` for CI; production elevation is via the logon task (`--serve --require-elevation`, `schtasks /rl HIGHEST`).
- Hostile-repo E2E was not run: it requires a disposable VM (never faked).
- Code signing, release publishing and third-party distribution notices are outside this cut.
