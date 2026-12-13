# ADR-003: Phase 0 gate go/no-go record

**Status:** DECIDED 2026-12-13 — **GO** with a revised latency envelope (original ≤3 s @2k criterion not met)
**Date:** 2026-12-12 (stub created during Phase 0 scaffolding; full rationale in PLAN.md §8)

## Decision

Gate results live in phase0/gate-results.json. Failure changes model/quant/context/scope BEFORE any task engine work. No criterion passes on assertion; each cites evidence or the missing run.

Decision taken 2026-12-13 (on the product owner's delegation):

- **Production model stays Heretic Q4_K_M** (`orion-heretic-q4km`, KV `q8_0`, 8192 ctx). It is the only candidate measured at 100/100 Spike B, 5/5 first-try tool calls, and stable 32k context at ~49 tok/s.
- **The original "first streamed piece ≤3 s @ ~2k-token prompt" criterion is NOT met** (measured 7.25 s; ~245 tok/s prompt ingestion, unchanged on a quiet host). It is kept in the record as failed, not waived silently.
- **Scope/context change (the PLAN-permitted remedy):** the adopted latency envelope is **≤3 s first streamed piece for uncached prompts up to ~700 tokens**, measured 2.69–2.71 s at 674 tokens. Prompts beyond that are covered by streaming plus prefix/KV caching; the ~2k figure (~7 s) is recorded as informational.
- **The 2B is documented as a latency fallback, not the primary.** `qwen3.5:2b` meets the original criterion (2.83 s @1750 tokens, 626 tok/s) but scored 95/100 on Spike B (one case returned no tool call 5/5) and its general task quality is unmeasured. Per-task routing is deferred: both models cannot stay resident on 6 GB, so switching would add multi-second load churn on the same GPU the latency goal depends on.

## Accepted risk

Interactive latency on long uncached prompts (~2k tokens) is ~7 s to first piece, not 3 s. Mitigations: streaming, prefix caching, keeping interactive turns short, and revisiting the 2B (or a future smaller model) if the product needs sub-3 s at 2k.

## Consequences

See PLAN.md §8 (risks and ADR register) and the phase gate evidence in `phase0/gate-results.json`. All Phase 0 model/hardware criteria pass under the revised envelope; the original criterion remains recorded as failed. Phase 1 may proceed; ADR-011 (licence) still blocks R1, not Phase 0/1 work.
