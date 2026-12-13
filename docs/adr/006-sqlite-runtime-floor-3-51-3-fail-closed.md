# ADR-006: SQLite runtime floor: >= 3.51.3, fail closed

**Status:** Accepted — packaged runtime verified 2026-12-13  
**Date:** 2026-12-12 (stub created during Phase 0 scaffolding; full rationale in PLAN.md §8)

## Decision

WAL-reset corruption fix (2026-03-13). Asserted at bootstrap/health/CI/packaging via require_sqlite_version(); below the floor the resident refuses to write action records. Host stock runtimes (3.45.1 / 3.49.1) are below the floor, so packaging bundles a verified DLL. See ADR-028.

## Evidence (2026-12-13)

`vendor/sqlite3/sqlite3.dll` is the official sqlite.org win-x64 DLL 3.55.0 (archive SHA3-256 matched the published value; DLL sha256 `1f6993a4…`; libversion_number 3055000). The PyInstaller one-folder build carries it byte-identically, and the packaged resident reports `sqlite_version` 3.55.0 at bootstrap (`phase0/results/spike-c-packaging.json`). Host runtimes still fail closed (exit 2) until packaged. CI wiring of the assertion is pending with Windows CI.

## Consequences

See PLAN.md §8 (risks and ADR register) and the phase gate evidence in `phase0/gate-results.json`. This stub records the decision and its default; amend with evidence links as spikes complete.
