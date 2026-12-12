#!/usr/bin/env python3
"""Phase 0 template-contract test for Orion (stdlib only).

Tests, per model (Heretic vs stock, identical prompts/settings):
- Constrained tool call with Orion's exact workspace.inspect tool schema
  (mirrored from src/orion/capabilities/workspace_inspect.py): returned
  tool name and arguments must parse and match the declared schema.
- At most ONE host repair attempt for a malformed tool call, then fail
  closed (mirrors application.cognitive.repair.repair_once).
- Stop/cancellation ends generation promptly and the server stays healthy.
- Stop tokens (<|im_end|>) do not leak into user-visible output.
- First streamed piece at/below 3 s for an ~2000-token prompt (gate).

Tool-call trials run with think=false (the host template contract);
the first-token test runs with default thinking. Everything is recorded
in the output JSON with the exact sampling settings used.
"""

from __future__ import annotations

import argparse
import json
import platform
import sys
import time
import urllib.error
import urllib.request
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

# Mirror of WorkspaceInspect.spec in
# src/orion/capabilities/workspace_inspect.py (keep in sync manually;
# this script is intentionally standalone stdlib like phase0_spike_a.py).
WORKSPACE_INSPECT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "path": {"type": "string"},
        "max_depth": {"type": "integer", "default": 3},
    },
    "required": ["path"],
}
TOOLS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "workspace.inspect",
            "description": "List workspace files and compute host-verified counts.",
            "parameters": WORKSPACE_INSPECT_SCHEMA,
        },
    }
]
TOOL_PROMPT = (
    "Inspect the workspace at F:\\WORK_IN_PROGRESS\\Orion_V2 and list its files. "
    "Use the workspace.inspect tool."
)
STOP_TOKENS = ("<|im_end|>", "<|endoftext|>", "<|im_start|>")


def http_json(
    url: str, payload: dict[str, Any] | None = None, timeout: int = 300
) -> dict[str, Any]:
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        parsed: dict[str, Any] = json.loads(response.read().decode("utf-8"))
        return parsed


def validate_tool_call(message: dict[str, Any]) -> tuple[bool, str]:
    """Validate first tool call against the declared schema. Returns (ok, reason)."""
    calls = message.get("tool_calls") or []
    if not calls:
        return False, "no tool call returned"
    call = calls[0]
    fn = call.get("function", {})
    if fn.get("name") != "workspace.inspect":
        return False, f"unexpected tool name: {fn.get('name')!r}"
    args = fn.get("arguments")
    if not isinstance(args, dict):
        return False, f"arguments is not an object: {type(args).__name__}"
    if "path" not in args:
        return False, "required argument 'path' missing"
    if not isinstance(args["path"], str) or not args["path"]:
        return False, "argument 'path' must be a non-empty string"
    if "max_depth" in args and not isinstance(args["max_depth"], int):
        return False, "argument 'max_depth' must be an integer"
    return True, "ok"


def chat_once(
    base_url: str, model: str, messages: list[dict[str, Any]], num_ctx: int
) -> dict[str, Any]:
    payload = {
        "model": model,
        "messages": messages,
        "tools": TOOLS,
        "stream": False,
        "think": False,
        "options": {"temperature": 0, "num_ctx": num_ctx, "num_predict": 256},
    }
    return http_json(base_url.rstrip("/") + "/api/chat", payload)


def run_tool_trials(base_url: str, model: str, repeats: int, num_ctx: int) -> dict[str, Any]:
    trials: list[dict[str, Any]] = []
    for _ in range(repeats):
        messages: list[dict[str, Any]] = [{"role": "user", "content": TOOL_PROMPT}]
        try:
            resp = chat_once(base_url, model, messages, num_ctx)
        except (urllib.error.URLError, TimeoutError) as exc:
            trials.append({"first_valid": False, "error": str(exc)})
            continue
        message = resp.get("message", {})
        ok, reason = validate_tool_call(message)
        record: dict[str, Any] = {
            "first_valid": ok,
            "first_reason": reason,
            "tool_calls": message.get("tool_calls"),
            "done_reason": resp.get("done_reason"),
            "stop_token_leak": any(tok in (message.get("content") or "") for tok in STOP_TOKENS),
        }
        if not ok:
            # ONE repair attempt, then fail closed (ROADMAP §6.3).
            repair_messages = [
                *messages,
                {"role": "assistant", "content": message.get("content") or ""},
                {
                    "role": "user",
                    "content": (
                        f"Your previous tool call was invalid: {reason}. "
                        "Reply with ONLY a corrected workspace.inspect tool call."
                    ),
                },
            ]
            try:
                repaired = chat_once(base_url, model, repair_messages, num_ctx)
                ok2, reason2 = validate_tool_call(repaired.get("message", {}))
            except (urllib.error.URLError, TimeoutError) as exc:
                ok2, reason2 = False, str(exc)
            record["repaired_valid"] = ok2
            record["repair_reason"] = reason2
        trials.append(record)
    first_valid = sum(1 for t in trials if t.get("first_valid"))
    after_repair = sum(1 for t in trials if t.get("first_valid") or t.get("repaired_valid"))
    return {
        "model": model,
        "repeats": repeats,
        "valid_first": first_valid,
        "valid_after_one_repair": after_repair,
        "valid_first_rate": first_valid / repeats if repeats else 0.0,
        "valid_after_one_repair_rate": after_repair / repeats if repeats else 0.0,
        "stop_token_leaks": sum(1 for t in trials if t.get("stop_token_leak")),
        "trials": trials,
    }


def run_cancellation_test(base_url: str, model: str, num_ctx: int) -> dict[str, Any]:
    payload = {
        "model": model,
        "messages": [
            {
                "role": "user",
                "content": "Write a very long detailed essay about the history of computing, "
                "with many paragraphs. Do not stop early.",
            }
        ],
        "stream": True,
        "options": {"temperature": 0, "num_ctx": num_ctx, "num_predict": 2048},
    }
    request = urllib.request.Request(
        base_url.rstrip("/") + "/api/chat",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    started = time.perf_counter()
    chunks = 0
    abort_elapsed: float | None = None
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            for raw_line in response:
                if raw_line.strip():
                    chunks += 1
                if chunks >= 3:
                    abort_elapsed = time.perf_counter() - started
                    break  # closing the response cancels generation
    except (urllib.error.URLError, TimeoutError) as exc:
        return {"model": model, "error": str(exc), "chunks_before_abort": chunks}
    # Server must still be healthy immediately after cancellation.
    healthy = False
    health_error: str | None = None
    try:
        version = http_json(base_url.rstrip("/") + "/api/version", timeout=20)
        healthy = bool(version.get("version"))
    except (urllib.error.URLError, TimeoutError) as exc:
        health_error = str(exc)
    return {
        "model": model,
        "chunks_before_abort": chunks,
        "abort_elapsed_s": abort_elapsed,
        "server_healthy_after_abort": healthy,
        "health_error": health_error,
    }


def run_first_token_test(base_url: str, model: str, num_ctx: int) -> dict[str, Any]:
    # ~2000-token prompt: ~8000 chars of filler at ~4 chars/token.
    filler_sentence = "The quick brown fox jumps over the lazy dog near the river bank. "
    filler = (filler_sentence * 130)[:8000]
    prompt = (
        filler + "\n\nQuestion: in one short sentence, why should software verify a file "
        "write after performing it?"
    )
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "stream": True,
        "options": {"temperature": 0, "num_ctx": num_ctx, "num_predict": 128},
    }
    request = urllib.request.Request(
        base_url.rstrip("/") + "/api/chat",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    started = time.perf_counter()
    first_piece_s: float | None = None
    final: dict[str, Any] = {}
    try:
        with urllib.request.urlopen(request, timeout=300) as response:
            for raw_line in response:
                if not raw_line.strip():
                    continue
                item = json.loads(raw_line.decode("utf-8"))
                message = item.get("message", {})
                if first_piece_s is None and (message.get("content") or message.get("thinking")):
                    first_piece_s = time.perf_counter() - started
                final.update(item)
    except (urllib.error.URLError, TimeoutError) as exc:
        return {"model": model, "error": str(exc)}
    return {
        "model": model,
        "prompt_chars": len(prompt),
        "prompt_eval_count": final.get("prompt_eval_count"),
        "first_piece_s": first_piece_s,
        "at_or_below_3s": (first_piece_s is not None and first_piece_s <= 3.0),
        "done_reason": final.get("done_reason"),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:11434")
    parser.add_argument("--models", required=True, help="Comma-separated Ollama tags")
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument("--num-ctx", type=int, default=8192)
    parser.add_argument("--skip-first-token", action="store_true")
    parser.add_argument("--output", default="phase0/template-contract-results.json")
    args = parser.parse_args()

    models = [m.strip() for m in args.models.split(",") if m.strip()]
    report: dict[str, Any] = {
        "schema_version": 1,
        "suite": "orion.phase0.template_contract",
        "started_at": datetime.now(UTC).isoformat(),
        "host": platform.platform(),
        "python": sys.version,
        "ollama_base_url": args.base_url,
        "ollama_version": http_json(args.base_url.rstrip("/") + "/api/version", timeout=20),
        "settings": {"temperature": 0, "num_ctx": args.num_ctx, "repeats": args.repeats},
        "tool_schema": WORKSPACE_INSPECT_SCHEMA,
        "models": {},
    }
    for model in models:
        print(f"Template contract: {model} ...", flush=True)
        entry: dict[str, Any] = {}
        entry["tool_trials"] = run_tool_trials(args.base_url, model, args.repeats, args.num_ctx)
        print(
            f"  valid_after_one_repair="
            f"{entry['tool_trials']['valid_after_one_repair']}/{args.repeats}",
            flush=True,
        )
        entry["cancellation"] = run_cancellation_test(args.base_url, model, args.num_ctx)
        print(f"  cancellation healthy={entry['cancellation'].get('server_healthy_after_abort')}")
        if not args.skip_first_token:
            entry["first_token_2k"] = run_first_token_test(args.base_url, model, args.num_ctx)
            print(f"  first_token_2k={entry['first_token_2k']}")
        report["models"][model] = entry
        Path(args.output).parent.mkdir(parents=True, exist_ok=True)
        Path(args.output).write_text(json.dumps(report, indent=2), encoding="utf-8")

    report["finished_at"] = datetime.now(UTC).isoformat()
    Path(args.output).write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"\nSaved: {Path(args.output).resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
