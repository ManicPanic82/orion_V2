#!/usr/bin/env python3
"""Windows-friendly Ollama benchmark runner for Orion Phase 0 Spike A.

Uses only the Python standard library. It does not install models, change drivers,
restart Ollama, or modify system environment variables.
"""

from __future__ import annotations

import argparse
import json
import platform
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


def http_json(
    url: str, payload: dict[str, Any] | None = None, timeout: int = 600
) -> dict[str, Any]:
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def stream_generate(url: str, payload: dict[str, Any], timeout: int) -> dict[str, Any]:
    request = urllib.request.Request(
        url, data=json.dumps(payload).encode("utf-8"), headers={"Content-Type": "application/json"}
    )
    started = time.perf_counter()
    first_piece_s: float | None = None
    final: dict[str, Any] = {}
    with urllib.request.urlopen(request, timeout=timeout) as response:
        for raw_line in response:
            if not raw_line.strip():
                continue
            item = json.loads(raw_line.decode("utf-8"))
            # Thinking models (qwen3.5) stream "thinking" before "response";
            # first piece counts either so latency-to-first-token is honest.
            if first_piece_s is None and (item.get("response") or item.get("thinking")):
                first_piece_s = time.perf_counter() - started
            final.update(item)
    final["client_elapsed_s"] = time.perf_counter() - started
    final["first_piece_s"] = first_piece_s
    return final


def gpu_snapshot() -> list[dict[str, str]]:
    exe = shutil.which("nvidia-smi")
    if not exe:
        return []
    try:
        result = subprocess.run(
            [
                exe,
                "--query-gpu=index,name,uuid,memory.used,memory.total,utilization.gpu",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        )
        rows = []
        for line in result.stdout.splitlines():
            parts = [part.strip() for part in line.split(",")]
            if len(parts) == 6:
                rows.append(
                    dict(
                        zip(
                            [
                                "index",
                                "name",
                                "uuid",
                                "memory_used_mib",
                                "memory_total_mib",
                                "utilization_pct",
                            ],
                            parts,
                            strict=False,
                        )
                    )
                )
        return rows
    except (subprocess.SubprocessError, OSError):
        return []


def ollama_tags(base_url: str) -> dict[str, Any]:
    return http_json(base_url.rstrip("/") + "/api/tags", timeout=20)


def run_case(
    base_url: str, model: str, context: int, predict: int, repeats: int, timeout: int
) -> dict[str, Any]:
    prompt = (
        "You are a concise assistant. Explain in two short sentences why a software "
        "application should verify a file write after performing it. Do not use a list."
    )
    options = {"num_ctx": context, "num_predict": predict, "temperature": 0}
    endpoint = base_url.rstrip("/") + "/api/generate"
    cold_payload = {
        "model": model,
        "prompt": prompt,
        "stream": True,
        "keep_alive": 0,
        "options": options,
    }
    cold = stream_generate(endpoint, cold_payload, timeout)
    # keep_alive=0 unloads the model after the cold measurement. Explicitly
    # reload and warm it before collecting steady-state samples.
    warmup_payload = {
        "model": model,
        "prompt": prompt,
        "stream": True,
        "keep_alive": "10m",
        "options": options,
    }
    warmup = stream_generate(endpoint, warmup_payload, timeout)
    warm_runs = []
    for _ in range(repeats):
        payload = {
            "model": model,
            "prompt": prompt,
            "stream": True,
            "keep_alive": "10m",
            "options": options,
        }
        warm_runs.append(stream_generate(endpoint, payload, timeout))

    def metrics(item: dict[str, Any]) -> dict[str, Any]:
        eval_count = int(item.get("eval_count", 0) or 0)
        eval_ns = int(item.get("eval_duration", 0) or 0)
        prompt_ns = int(item.get("prompt_eval_duration", 0) or 0)
        return {
            "first_piece_s": item.get("first_piece_s"),
            "client_elapsed_s": item.get("client_elapsed_s"),
            "load_s": (int(item.get("load_duration", 0) or 0) / 1e9),
            "prompt_tokens": item.get("prompt_eval_count"),
            "prompt_eval_s": prompt_ns / 1e9,
            "generated_tokens": eval_count,
            "generation_s": eval_ns / 1e9,
            "tokens_per_second": (eval_count / (eval_ns / 1e9)) if eval_ns else None,
            "done_reason": item.get("done_reason"),
        }

    return {
        "model": model,
        "num_ctx": context,
        "num_predict": predict,
        "cold": metrics(cold),
        "warmup": metrics(warmup),
        "warm": [metrics(x) for x in warm_runs],
        "gpu_before": gpu_snapshot(),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True, help="Exact Ollama model tag to benchmark")
    parser.add_argument("--base-url", default="http://127.0.0.1:11434")
    parser.add_argument("--contexts", default="4096,8192,16384,32768")
    parser.add_argument("--predict", type=int, default=256)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--timeout", type=int, default=900)
    parser.add_argument("--output", default="phase0-spike-a-results.json")
    args = parser.parse_args()

    contexts = [int(x.strip()) for x in args.contexts.split(",") if x.strip()]
    if not contexts or any(x < 512 for x in contexts):
        parser.error("--contexts must contain positive context sizes")
    if args.repeats < 1:
        parser.error("--repeats must be at least 1")

    try:
        tags = ollama_tags(args.base_url)
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        print(f"Cannot reach Ollama at {args.base_url}: {exc}", file=sys.stderr)
        return 2

    installed = {item.get("name") for item in tags.get("models", [])}
    if args.model not in installed:
        print(
            f"Model tag not found: {args.model}\nInstalled: {sorted(x for x in installed if x)}",
            file=sys.stderr,
        )
        return 2

    report: dict[str, Any] = {
        "schema_version": 1,
        "suite": "orion.phase0.spike_a",
        "started_at": datetime.now(UTC).isoformat(),
        "host": platform.platform(),
        "python": sys.version,
        "ollama_base_url": args.base_url,
        "ollama_version": http_json(args.base_url.rstrip("/") + "/api/version", timeout=20),
        "model": args.model,
        "model_metadata": next(
            (m for m in tags.get("models", []) if m.get("name") == args.model), {}
        ),
        "kv_cache_type": "RECORD_MANUALLY: OLLAMA_KV_CACHE_TYPE at Ollama server startup",
        "cuda_visible_devices": "RECORD_MANUALLY: process environment of Ollama server",
        "gpu_initial": gpu_snapshot(),
        "sqlite_version": __import__("sqlite3").sqlite_version,
        "cases": [],
    }

    Path(args.output).parent.mkdir(parents=True, exist_ok=True)

    for context in contexts:
        print(f"Benchmarking {args.model} | num_ctx={context} ...", flush=True)
        try:
            case = run_case(
                args.base_url, args.model, context, args.predict, args.repeats, args.timeout
            )
            report["cases"].append(case)
            Path(args.output).write_text(json.dumps(report, indent=2), encoding="utf-8")
            warm_rates = [x["tokens_per_second"] for x in case["warm"] if x["tokens_per_second"]]
            rate = sum(warm_rates) / len(warm_rates) if warm_rates else 0
            print(
                f"  cold first-piece={case['cold']['first_piece_s']}s; warm mean={rate:.2f} tok/s"
            )
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            report["cases"].append({"num_ctx": context, "error": str(exc)})
            Path(args.output).write_text(json.dumps(report, indent=2), encoding="utf-8")
            print(f"  FAILED: {exc}", file=sys.stderr)

    report["finished_at"] = datetime.now(UTC).isoformat()
    report["gpu_final"] = gpu_snapshot()
    Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    Path(args.output).write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"\nSaved: {Path(args.output).resolve()}")
    print(f"SQLite: {report['sqlite_version']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
