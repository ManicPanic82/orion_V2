# ADR-001: Model artifact, SHA-256 pinning, and GPU UUID

**Status:** Accepted — Spike A evidence recorded 2026-12-12  
**Date:** 2026-12-12 (stub created during Phase 0 scaffolding; full rationale in PLAN.md §8)

## Decision

Heretic Q4_K_M is pinned by GGUF digest; inference pinned to the GTX 1660 by UUID. The GTX 980 is display-only (CC 5.2 cannot compute in Ollama) and VRAM is never pooled. Shard SHA-256s, HF revision, and blob digest are recorded in phase0/gate-results.json.

## Evidence (2026-12-12)

`mradermacher/Qwen3.5-4B-heretic-GGUF` @ `4f2a13aa8e005270e8799d43e712daf14c592bd3`: Q4_K_M SHA-256 `c053dcec…047b38`, Q5_K_M `a4ecef55…cd97` (both match HF LFS digests); Ollama tags `orion-heretic-q4km` / `orion-heretic-q5km`; mmproj excluded. GPU pin verified (`ollama ps` 100% GPU on the 1660, 980 untouched; host driver now 572.83). Production pick: Q4_K_M + KV `q8_0` @ 8192 ctx (~49 tok/s warm, validated to 32768; Q5_K_M ~44 tok/s, no Spike B advantage measured — only Q4 was eval'd). See `phase0/results/gpu-pin-and-import-evidence.json` and `phase0/gate-results.json`.

## Consequences

See PLAN.md §8 (risks and ADR register) and the phase gate evidence in `phase0/gate-results.json`. This stub records the decision and its default; amend with evidence links as spikes complete.
