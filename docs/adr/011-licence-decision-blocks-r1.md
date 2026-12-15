# ADR-011: Licence decision

**Status:** Accepted 2026-12-15
**Date:** 2026-12-12 (stub created during Phase 0 scaffolding; full rationale in PLAN.md §8)

## Decision

The owner decided on 2026-12-15: **no licence is granted for Orion's own code** ("no license needed"). No `LICENSE` or `NOTICE` file is added. Absent an explicit licence, the default is all rights reserved (proprietary); `pyproject.toml` records that instead of the earlier "SEE ADR-011" placeholder. R1 is no longer blocked by this decision.

Note recorded for the owner, not acted on: bundled third-party components keep their own licences (PySide6 is LGPL). If Orion is ever distributed as a binary, those obligations (notices, relinking options) are the owner's responsibility at distribution time. This decision covers Orion's own code only.

## Consequences

See PLAN.md §8 (risks and ADR register) and the phase gate evidence in `phase5/gate-results.json`. The gate criterion `license_notice` is waived by this explicit owner decision.
