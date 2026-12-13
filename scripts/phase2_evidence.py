#!/usr/bin/env python3
"""Phase 2 evidence: real Ollama conversation, device pin, prompt tokens.

Runs against a pinned Ollama instance (default http://127.0.0.1:11435) with
the Heretic model imported in Phase 0. Performs a two-turn conversation
through the real OllamaAdapter + budgeted request builder, verifies the
loaded model runs on the pinned GPU, and writes phase2/results/real-ollama.json.

    python scripts/phase2_evidence.py [--base-url URL] [--model TAG] [--expected-uuid UUID]
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "phase2" / "results" / "real-ollama.json"
GTX_1660_UUID = "GPU-3f03f7df-a4b6-a9ce-cd89-634b10448db7"


async def _turn(adapter, request):
    chunks = []
    async for chunk in adapter.generate(request):
        chunks.append(chunk)
    return chunks


def main() -> int:
    from orion.application.cognitive.context_budget import ContextBudget
    from orion.application.cognitive.request_builder import HistoryTurn, build_request
    from orion.infrastructure.model.device import verify_device
    from orion.infrastructure.model.ollama_adapter import OllamaAdapter

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:11435")
    parser.add_argument("--model", default="orion-heretic-q4km:latest")
    parser.add_argument("--expected-uuid", default=GTX_1660_UUID)
    parser.add_argument("--num-ctx", type=int, default=8192)
    parser.add_argument(
        "--read-timeout-s",
        type=float,
        default=600.0,
        help="per-chunk read timeout; the desktop GPU may be shared",
    )
    args = parser.parse_args()
    parsed = urlparse(args.base_url)
    adapter = OllamaAdapter(
        host=parsed.hostname or "127.0.0.1",
        port=parsed.port or 11435,
        model_id=args.model,
        num_ctx=args.num_ctx,
        gpu_uuid=args.expected_uuid,
        read_timeout_s=args.read_timeout_s,
    )
    budget = ContextBudget.for_context(args.num_ctx)

    first_request = build_request(
        request_id="req_turn_1",
        model_id=args.model,
        system_prompt="You are Orion. Answer in one short sentence.",
        history=[],
        user_message="Say hello and name one thing you can do.",
        budget=budget,
        num_ctx=args.num_ctx,
        deadline_ms=900_000,
    )
    chunks_1 = asyncio.run(_turn(adapter, first_request))
    reply_1 = "".join(c.text for c in chunks_1 if c.kind == "delta")
    usage_1 = next((c for c in chunks_1 if c.kind == "usage"), None)

    second_request = build_request(
        request_id="req_turn_2",
        model_id=args.model,
        system_prompt="You are Orion. Answer in one short sentence.",
        history=[
            HistoryTurn(role="user", content=first_request.messages[-1].content),
            HistoryTurn(role="assistant", content=reply_1),
        ],
        user_message="And what did I just ask you?",
        budget=budget,
        num_ctx=args.num_ctx,
        deadline_ms=900_000,
    )
    chunks_2 = asyncio.run(_turn(adapter, second_request))
    reply_2 = "".join(c.text for c in chunks_2 if c.kind == "delta")
    usage_2 = next((c for c in chunks_2 if c.kind == "usage"), None)

    device = verify_device(adapter, args.expected_uuid)
    errors = [c.text for c in chunks_1 + chunks_2 if c.kind == "error"]

    record = {
        "suite": "orion.phase2.real_ollama",
        "recorded_at": datetime.now(UTC).isoformat(),
        "base_url": args.base_url,
        "model": args.model,
        "num_ctx": args.num_ctx,
        "budget_total": budget.total,
        "device": {
            "pinned": device.pinned,
            "expected_uuid": device.expected_uuid,
            "loaded_device": device.loaded_device,
            "compute_gpu_uuids": device.compute_gpu_uuids,
            "env_uuid": device.env_uuid,
            "reason": device.reason,
        },
        "turn_1": {
            "reply": reply_1,
            "prompt_tokens": usage_1.prompt_tokens if usage_1 else None,
            "completion_tokens": usage_1.completion_tokens if usage_1 else None,
            "estimated_prompt_tokens": sum(
                max(1, len(m.content) // 4) for m in first_request.messages
            ),
            "num_predict": first_request.num_predict,
        },
        "turn_2": {
            "reply": reply_2,
            "prompt_tokens": usage_2.prompt_tokens if usage_2 else None,
            "completion_tokens": usage_2.completion_tokens if usage_2 else None,
        },
        "errors": errors,
    }
    record["passed"] = bool(not errors and reply_1.strip() and reply_2.strip() and device.pinned)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(record, indent=2), encoding="utf-8")
    print(json.dumps(record, indent=2))
    adapter.close()
    return 0 if record["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
