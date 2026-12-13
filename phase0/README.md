# Phase 0 Spike A — model import and hardware benchmark

**Status:** Spike A + Spike B executed 2026-12-12 (Heretic Q4_K_M/Q5_K_M imported, GPU pin verified, full sweep, template contract, 20-case eval — raw results in `results/`). Spike C executed 2026-12-13 (one-folder packaging with verified SQLite 3.55.0, DACL pipe, packaged resident + UI verified). Gate DECIDED 2026-12-13: **GO** with a revised latency envelope (ADR-003); the original ≤3 s @2k first-token criterion remains recorded as failed (measured ~7.2 s). See `gate-results.json`.  
**Scope:** model artifact integrity, text-only import, GPU pinning, context/KV/quantisation sweep, latency/throughput/VRAM, and SQLite version evidence.

## Important constraints

- Use the GTX 1660 6 GB by UUID. The GTX 980 is not a supported compute target under the recorded driver 560.94 / compute capability 5.2 combination. VRAM is not pooled.
- Do not change drivers or install another Python/CUDA stack for this spike.
- Keep Ollama at the existing local endpoint. Do not expose it to the LAN.
- Exclude every `mmproj` / vision projector file. This spike is text-only.
- Record the exact Hugging Face repository revision, every shard filename, each shard SHA-256, and the model blob digest.
- The harness is measurement-only: it does not change Ollama environment variables, restart the service, or download/import models.

## 1. Capture the baseline

In PowerShell:

```powershell
ollama --version
ollama list
ollama ps
nvidia-smi --query-gpu=index,name,uuid,memory.used,memory.total,driver_version --format=csv
python -c "import sqlite3; print(sqlite3.sqlite_version)"
Get-ChildItem Env:CUDA_VISIBLE_DEVICES,Env:OLLAMA_KV_CACHE_TYPE -ErrorAction SilentlyContinue
```

Record the Ollama server process environment separately. A variable set in a PowerShell window after the Ollama service has started does not change the service's environment.

## 2. Import the text-only GGUF

Download the exact `mradermacher/Qwen3.5-4B-heretic-GGUF` Q4_K_M shard set from Hugging Face, retaining the repository revision and file list. Do not guess shard names: use the actual downloaded filenames. Hash every shard:

```powershell
Get-ChildItem "E:\Output_Folder\Orion\models\heretic-q4" -File -Filter "*.gguf" | Get-FileHash -Algorithm SHA256
```

Create a Modelfile in that folder. Its `FROM` line must match the actual downloaded filename. As of HF revision `4f2a13aa8e005270e8799d43e712daf14c592bd3` the text weights are single (non-split) files named with a dot before the quantisation, e.g.:

```text
FROM ./Qwen3.5-4B-heretic.Q4_K_M.gguf
```

(Repo copies of these Modelfiles live in `phase0/modelfiles/`.) The `mmproj` projector files in the same repo (`Qwen3.5-4B-heretic.mmproj-*.gguf`) must NOT be downloaded or referenced — this spike is text-only.

Import with a unique tag and verify it appears:

```powershell
ollama create orion-heretic-q4km -f .\Modelfile
ollama show orion-heretic-q4km
```

Do not import the projector or mix shards from different revisions. Capture the resulting Ollama model digest from `ollama list` / `ollama show`.

Repeat for Q5_K_M only after obtaining and hashing its matching shard set. Keep Q4 and Q5 in separate directories and use distinct tags.

## 3. Pin Ollama to the GTX 1660

Use the GTX 1660 UUID captured in step 1. Set `CUDA_VISIBLE_DEVICES=<1660 UUID>` in the Ollama server's actual launch environment, then restart Ollama using the same service/startup mechanism already in use. Do not use the GTX 980 UUID. Verify with `ollama ps` and `nvidia-smi` during generation. If Ollama still falls back to CPU or uses the wrong device, stop and record the failure rather than tuning around it.

## 4. Run the benchmark harness

The harness requires Python standard library only:

```powershell
python .\scripts\phase0_spike_a.py --model orion-heretic-q4km --contexts 4096,8192,16384,32768 --repeats 5 --output .\phase0\heretic-q4km-f16.json
```

It records cold-load and warm-request timings, first streamed piece latency, prompt/generation token counts, generation tok/s, GPU snapshots, Ollama version, model metadata, Python/platform and SQLite version.

The harness deliberately records KV cache type and CUDA visibility as manual evidence. Run the complete matrix as separate, labelled runs:

| Model quant | Ollama KV cache | Context sizes |
|---|---|---|
| Q4_K_M | f16 | 4096, 8192, 16384, 32768 |
| Q4_K_M | q8_0 | 4096, 8192, 16384, 32768 |
| Q5_K_M | f16 | 4096, 8192, 16384, 32768 |
| Q5_K_M | q8_0 | 4096, 8192, 16384, 32768 |

Set `OLLAMA_KV_CACHE_TYPE` in the Ollama server environment before starting it for each KV run. Do not assume a shell-local environment variable affects an already-running service. Capture the effective server environment and restart evidence with each result file.

Also run the stock baseline with the same prompt, context, KV type, and repeat count:

```powershell
python .\scripts\phase0_spike_a.py --model qwen3.5:4b --contexts 4096,8192,16384,32768 --repeats 5 --output .\phase0\stock-qwen35-4b-f16.json
```

## 5. Template contract and gate

The timing harness is not the template-contract test. Before accepting a model, separately test:
- A constrained tool-call request with the exact Ollama tool schema used by Orion.
- The returned tool name and arguments parse as valid JSON and match the declared schema.
- A malformed tool response can be repaired once, then fails closed.
- Stop/cancellation ends generation promptly.
- Stop tokens do not leak into user-visible output.
- Compare Heretic and stock `qwen3.5:4b` on identical prompts and settings.

Record at least five repeats for the Phase 0 evaluation. Do not label model review as verified completion.

## 6. Evidence and exit criteria

Store raw JSON result files under `phase0/results/` and a human-reviewed summary at `phase0/gate-results.json`. Do not commit model weights. The gate is not passed unless evidence shows:

- Stable GPU execution on the GTX 1660, no silent CPU fallback.
- At least 8192 context on the single 6 GB GPU.
- At least 10 generated tokens/second.
- First streamed piece at or below 3 seconds for the 2k-token prompt test (the current harness prompt is a smoke prompt, not the final 2k-token gate prompt).
- At least 95% valid tool calls with one repair.
- At least 90% correct capability selection.
- SQLite runtime version at least 3.51.3.

**Current status: NOT PASSED (one criterion).** Spike A + Spike B executed 2026-12-12: Heretic Q4_K_M recommended (KV `q8_0`, 8192 ctx; validated to 32768 at ~49 tok/s), GPU pin verified by UUID, template contract 5/5 first-try valid (both models, 0 stop-token leaks, cancellation healthy), Spike B 100/100 correct+valid (both models). Spike C executed 2026-12-13: one-folder PyInstaller build (`orion.exe` + `orion-resident.exe`) carrying the verified SQLite 3.55.0 DLL; packaged resident served the DACL pipe (status/stop/shutdown) and the packaged UI launched offscreen. The only failing criterion is first streamed piece ≤3 s for the ~2k-token prompt (measured 7.25 s Heretic / 7.21 s stock; ~245 tok/s prompt ingestion, unchanged on a quiet host — see `results/first-token-diagnostic.json`). Per-criterion evidence lives in `gate-results.json`. No gate pass is claimed; a gate-review decision on the first-token criterion is required before task-engine work.
