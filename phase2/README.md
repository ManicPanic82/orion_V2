# Phase 2 — Local intelligence

**Status:** COMPLETE 2026-12-13. Acceptance recorded in `gate-results.json`; measured artifacts in `results/`.

## What Phase 2 delivers

- **Model layer**: provider-neutral `ModelProvider` port; the only Ollama HTTP code is `OllamaAdapter` (NDJSON streaming → `delta` / `thinking` / `tool_call` / `usage` / `done`, per-chunk read timeout and total deadline, in-flight cancel registry, health/inventory probes, device pin + no-cloud server env). Test-only `FakeModelProvider` lives in `tests/fakes/`.
- **Budgeted context**: `ContextBudget.for_context(num_ctx)` (sums exactly to the window) and `build_request` (system/tools/history/tool-output pools, explicit truncation marker, final budget assertion).
- **Persistent conversations**: migration 007 `conversations` + `messages`, `ConversationStore` (restart-safe, insertion-ordered).
- **Resident chat**: poll-based session protocol (`chat_start` / `chat_poll` / `cancel`) because a synchronous named-pipe handle must never have a pending read and write at once; Stop/shutdown cancel chats and persist a `[cancelled]` marker. Conversations and budgeted history are restored per turn.
- **Device pin**: `verify_device` checks loaded-model GPU residency, compute-process UUIDs (`nvidia-smi`) and `CUDA_VISIBLE_DEVICES`; CPU fallback or the wrong GPU is rejected.
- **Chat UI**: Chat page (conversation list, history restore, polled streaming, Cancel) added as the first nav destination.

## Evidence

| Artifact | Meaning |
|---|---|
| `gate-results.json` | Per-criterion acceptance with evidence |
| `results/real-ollama.json` | Two real turns on the pinned 1660, prompt tokens 37/66, device pinned |
| `results/provider-restart.json` | Kill → error chunk (no crash) → restart → healthy |

Reproduce:

```powershell
python -m pytest tests -q
# with a pinned Ollama instance running:
python scripts/phase2_evidence.py
python scripts/phase2_provider_restart.py --pid <server pid>
```
