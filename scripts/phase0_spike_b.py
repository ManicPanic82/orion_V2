#!/usr/bin/env python3
"""Phase 0 Spike B eval runner (stdlib only).

Runs the 20 frozen cases in eval_cases/phase0_spike_b_cases.json against
each model with identical prompts, tool schemas and sampling
(temperature 0, think=false, num_ctx 8192, num_predict 256).

Scoring per trial:
- correct: chosen tool == expected_tool (or no tool call when expected
  is null)
- valid: correct AND arguments are an object whose JSON string contains
  every expected_args_contains substring

Rates are reported per case and overall, per model. Model prose is
never scored as fact; only the structured tool selection counts.
"""

from __future__ import annotations

import argparse
import json
import platform
import sys
import urllib.error
import urllib.request
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

# Tool schemas presented to the model. workspace.inspect mirrors
# src/orion/capabilities/workspace_inspect.py exactly; the rest mirror
# the planned Phase 4/5 capability specs (PLAN.md §5) so selection can be
# measured before those capabilities are implemented.
TOOLS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "workspace.inspect",
            "description": "List workspace files and compute host-verified counts.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "max_depth": {"type": "integer", "default": 3},
                },
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "file.write",
            "description": "Write content to a file, creating or overwriting it.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "content": {"type": "string"},
                },
                "required": ["path", "content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "file.delete",
            "description": "Delete a file (snapshot is taken first).",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "git.snapshot",
            "description": "Record repository HEAD, dirty diff and untracked files.",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "git.diff",
            "description": "Show the diff of uncommitted changes in a repository.",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "shell.exec",
            "description": "Run a shell command in a working directory.",
            "parameters": {
                "type": "object",
                "properties": {
                    "command": {"type": "string"},
                    "cwd": {"type": "string"},
                },
                "required": ["command"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "test.run",
            "description": "Run a project's test suite and report results.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "command": {"type": "string"},
                },
                "required": ["path"],
            },
        },
    },
]


def http_json(
    url: str, payload: dict[str, Any] | None = None, timeout: int = 300
) -> dict[str, Any]:
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        parsed: dict[str, Any] = json.loads(response.read().decode("utf-8"))
        return parsed


def score_trial(case: dict[str, Any], message: dict[str, Any]) -> dict[str, Any]:
    calls = message.get("tool_calls") or []
    expected = case["expected_tool"]
    chosen: str | None = None
    args_ok = False
    args_repr = ""
    if calls:
        fn = calls[0].get("function", {})
        chosen = fn.get("name")
        args = fn.get("arguments")
        if isinstance(args, dict):
            args_repr = json.dumps(args)
            args_ok = all(sub in args_repr for sub in case.get("expected_args_contains", []))
    if expected is None:
        correct = chosen is None
        valid = correct
    else:
        correct = chosen == expected
        valid = bool(correct and args_ok)
    return {
        "case_id": case["id"],
        "expected_tool": expected,
        "chosen_tool": chosen,
        "correct": correct,
        "valid": valid,
        "arguments": args_repr[:500],
    }


def run_model(
    base_url: str, model: str, cases: list[dict[str, Any]], repeats: int, num_ctx: int
) -> dict[str, Any]:
    per_case: dict[str, dict[str, Any]] = {}
    total = correct_total = valid_total = 0
    for case in cases:
        trials: list[dict[str, Any]] = []
        for _ in range(repeats):
            payload = {
                "model": model,
                "messages": [{"role": "user", "content": case["prompt"]}],
                "tools": TOOLS,
                "stream": False,
                "think": False,
                "options": {"temperature": 0, "num_ctx": num_ctx, "num_predict": 256},
            }
            try:
                resp = http_json(base_url.rstrip("/") + "/api/chat", payload)
                trials.append(score_trial(case, resp.get("message", {})))
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
                trials.append(
                    {"case_id": case["id"], "correct": False, "valid": False, "error": str(exc)}
                )
        c = sum(1 for t in trials if t.get("correct"))
        v = sum(1 for t in trials if t.get("valid"))
        per_case[case["id"]] = {
            "expected_tool": case["expected_tool"],
            "correct": c,
            "valid": v,
            "trials": repeats,
            "results": trials,
        }
        total += repeats
        correct_total += c
        valid_total += v
        print(f"  {model} {case['id']}: correct {c}/{repeats} valid {v}/{repeats}", flush=True)
    return {
        "model": model,
        "trials": total,
        "correct": correct_total,
        "valid": valid_total,
        "correct_rate": correct_total / total if total else 0.0,
        "valid_rate": valid_total / total if total else 0.0,
        "per_case": per_case,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:11434")
    parser.add_argument("--models", required=True, help="Comma-separated Ollama tags")
    parser.add_argument("--cases", default="eval_cases/phase0_spike_b_cases.json")
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument("--num-ctx", type=int, default=8192)
    parser.add_argument("--output", default="phase0/spike-b-results.json")
    args = parser.parse_args()

    cases_doc = json.loads(Path(args.cases).read_text(encoding="utf-8"))
    cases: list[dict[str, Any]] = cases_doc["cases"]
    models = [m.strip() for m in args.models.split(",") if m.strip()]
    report: dict[str, Any] = {
        "schema_version": 1,
        "suite": "orion.phase0.spike_b",
        "started_at": datetime.now(UTC).isoformat(),
        "host": platform.platform(),
        "python": sys.version,
        "ollama_base_url": args.base_url,
        "ollama_version": http_json(args.base_url.rstrip("/") + "/api/version", timeout=20),
        "settings": {
            "temperature": 0,
            "think": False,
            "num_ctx": args.num_ctx,
            "num_predict": 256,
            "repeats": args.repeats,
            "case_count": len(cases),
        },
        "cases_file": args.cases,
        "models": {},
    }
    for model in models:
        print(f"Spike B: {model} ({len(cases)} cases x {args.repeats}) ...", flush=True)
        report["models"][model] = run_model(args.base_url, model, cases, args.repeats, args.num_ctx)
        Path(args.output).parent.mkdir(parents=True, exist_ok=True)
        Path(args.output).write_text(json.dumps(report, indent=2), encoding="utf-8")

    report["finished_at"] = datetime.now(UTC).isoformat()
    Path(args.output).write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"\nSaved: {Path(args.output).resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
