#!/usr/bin/env python3
"""Phase 2 evidence: provider loss and restart.

Given a running pinned Ollama server (--pid + --base-url), this script:
1. records health() healthy and one successful generate;
2. terminates the server process;
3. records health() unreachable and generate -> error chunk (no crash);
4. restarts ``ollama serve`` with the same pin environment;
5. records health() healthy again and a successful generate.
Writes phase2/results/provider-restart.json.

    python scripts/phase2_provider_restart.py --pid <server pid>
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlparse

import httpx

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "phase2" / "results" / "provider-restart.json"
OLLAMA_EXE = Path(
    os.environ.get("OLLAMA_EXE", r"C:\Users\Richard\AppData\Local\Programs\Ollama\ollama.exe")
)


def _request(model: str) -> object:
    from orion.application.ports.model import LabelledMessage, ModelRequest
    from orion.shared.enums import SourceLabel

    return ModelRequest(
        request_id="req_restart",
        model_id=model,
        messages=(
            LabelledMessage(role="user", content="Say hi in one word.", source=SourceLabel.USER),
        ),
        tools=(),
        num_ctx=8192,
        num_predict=16,
        temperature=0.0,
        thinking=False,
        stop=(),
        deadline_ms=120_000,
    )


async def _generate(adapter, request) -> dict:
    kinds: list[str] = []
    text = ""
    async for chunk in adapter.generate(request):
        kinds.append(chunk.kind)
        if chunk.kind == "delta":
            text += chunk.text
    return {"kinds": kinds, "text": text, "error": "error" in kinds}


def _wait_http(url: str, timeout_s: float) -> bool:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        try:
            if httpx.get(url + "/api/version", timeout=2.0).status_code == 200:
                return True
        except httpx.HTTPError:
            pass
        time.sleep(1.0)
    return False


def main() -> int:
    from orion.infrastructure.model.ollama_adapter import OllamaAdapter

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pid", type=int, required=True)
    parser.add_argument("--base-url", default="http://127.0.0.1:11435")
    parser.add_argument("--model", default="orion-heretic-q4km:latest")
    parser.add_argument("--gpu-uuid", default=None)
    args = parser.parse_args()
    parsed = urlparse(args.base_url)
    adapter = OllamaAdapter(
        host=parsed.hostname or "127.0.0.1",
        port=parsed.port or 11435,
        model_id=args.model,
        num_ctx=8192,
        gpu_uuid=args.gpu_uuid,
        read_timeout_s=600.0,
    )
    request = _request(args.model)
    record: dict[str, object] = {
        "suite": "orion.phase2.provider_restart",
        "recorded_at": datetime.now(UTC).isoformat(),
        "base_url": args.base_url,
        "model": args.model,
    }

    before_health = adapter.health()
    before = asyncio.run(_generate(adapter, request))
    record["before"] = {"health_ok": before_health.healthy, "generate": before}

    subprocess.run(["taskkill", "/PID", str(args.pid), "/F"], capture_output=True, check=False)
    time.sleep(2.0)

    down_health = adapter.health()
    down = asyncio.run(_generate(adapter, request))
    record["down"] = {
        "health_ok": down_health.healthy,
        "error": down_health.error,
        "generate": down,
    }

    env = os.environ.copy()
    env["OLLAMA_HOST"] = f"{parsed.hostname}:{parsed.port}"
    if args.gpu_uuid:
        env["CUDA_VISIBLE_DEVICES"] = args.gpu_uuid
    env["OLLAMA_NO_CLOUD"] = "1"
    log = ROOT / "phase2" / "results" / "provider-restart-ollama.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("ab") as log_file:
        restarted = subprocess.Popen(
            [str(OLLAMA_EXE), "serve"], env=env, stdout=log_file, stderr=log_file
        )
    record["restarted_pid"] = restarted.pid
    healthy = _wait_http(args.base_url, timeout_s=90)
    after_health = adapter.health() if healthy else down_health
    after = asyncio.run(_generate(adapter, request)) if healthy else None
    record["after"] = {"health_ok": after_health.healthy, "generate": after}

    record["passed"] = bool(
        before_health.healthy
        and not before["error"]
        and not down_health.healthy
        and down["error"]
        and healthy
        and after is not None
        and not after["error"]
    )
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(record, indent=2), encoding="utf-8")
    print(json.dumps(record, indent=2))
    adapter.close()
    return 0 if record["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
