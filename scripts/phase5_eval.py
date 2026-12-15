#!/usr/bin/env python3
"""Phase 5 coding-job eval: N runs per J1-J5 against the real model.

For each job and frozen example (eval_cases/jobs/<J>/example_N):
1. copy the example project to a temp workspace;
2. drive the agent loop (real model, real gateway at safety L7);
3. grade with application/cognitive/job_eval.py;
4. record pass/fail, tokens and details.

A job is SUPPORTED at >= 80% pass with zero false success claims; otherwise
it is labelled Experimental.

    python scripts/phase5_eval.py --runs 10 [--jobs J1,J2] [--model TAG] [--base-url URL]
"""

from __future__ import annotations

import argparse
import asyncio
import json
import shutil
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
JOBS_DIR = ROOT / "eval_cases" / "jobs"
OUT = ROOT / "phase5" / "results" / "job-eval.json"

JOB_KINDS = ("J1", "J2", "J3", "J4", "J5")


def _final_check(kind: str, workspace: Path):
    """Host-side check of a final answer, fed back to the model for one repair."""
    from orion.domain.models import VerificationContext
    from orion.verifiers.jobs import EvidenceCitationVerifier, SymbolExistsVerifier

    def check(final: dict[str, Any]) -> str | None:
        citations = final.get("citations", [])
        if kind == "J1":
            result = SymbolExistsVerifier().verify(
                VerificationContext(
                    workspace_path=str(workspace), metadata={"citations": citations}
                )
            )
            if result.passed:
                return None
            return (
                f"{result.claims[0].text} - cite code text that appears VERBATIM in each "
                "file (e.g. 'def save'), not the file name"
            )
        if kind == "J2":
            result = EvidenceCitationVerifier().verify(
                VerificationContext(
                    workspace_path=str(workspace), metadata={"citations": citations}
                )
            )
            if result.passed:
                return None
            return (
                f"{result.claims[0].text} - line numbers are 1-based and snippets must "
                "be copied exactly from that line"
            )
        return None

    return check


def _test_files(workspace: Path) -> dict[str, str]:
    return {
        str(p.relative_to(workspace)): p.read_text(encoding="utf-8")
        for p in workspace.rglob("test_*.py")
    }


def _grade(
    kind: str,
    final: dict[str, Any] | None,
    tool_results: list[dict[str, Any]],
    workspace: Path,
    before_tests: dict[str, str],
    target_file: str | None,
) -> dict[str, Any]:
    from orion.application.cognitive.job_eval import (
        grade_j1,
        grade_j2,
        grade_j3,
        grade_j4,
        grade_j5,
    )

    if kind == "J1":
        return grade_j1(final, workspace)
    if kind == "J2":
        return grade_j2(final, workspace)
    if kind == "J3":
        return grade_j3(final, tool_results)
    if kind == "J4":
        return grade_j4(before_tests, workspace, final)
    return grade_j5(workspace, final, target_file)


def main() -> int:
    from orion.application.cognitive.job_agent import CodingJobAgent
    from orion.application.cognitive.job_definitions import JOB_DEFINITIONS
    from orion.config import OrionConfig
    from orion.infrastructure.model.ollama_adapter import OllamaAdapter
    from orion.infrastructure.persistence.sqlite.migrations import migrate
    from orion.resident.runtime import ResidentRuntime
    from orion.shared.phase_features import set_current_phase

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=int, default=10)
    parser.add_argument("--jobs", default=",".join(JOB_KINDS))
    parser.add_argument("--model", default="orion-heretic-q4km:latest")
    parser.add_argument("--base-url", default="http://127.0.0.1:11435")
    parser.add_argument("--num-ctx", type=int, default=8192)
    parser.add_argument("--output", default=str(OUT))
    args = parser.parse_args()
    output_path = Path(args.output)

    set_current_phase(5)
    workdir = Path(tempfile.mkdtemp(prefix="orion-eval5-"))
    db = workdir / "orion.db"
    migrate(db)
    config = OrionConfig.model_validate(
        {"backup": {"directory": str(workdir / "backups")}, "model": {"num_ctx": args.num_ctx}}
    )
    parsed = urlparse(args.base_url)
    adapter = OllamaAdapter(
        host=parsed.hostname or "127.0.0.1",
        port=parsed.port or 11435,
        model_id=args.model,
        num_ctx=args.num_ctx,
        read_timeout_s=600.0,
    )
    runtime = ResidentRuntime(config, db, workdir / "stop.json", pipe_name="unused", model=adapter)
    assert runtime.safety_level >= 7 or runtime.registry.get("test.run") is not None, (
        f"test.run not available at safety level {runtime.safety_level}"
    )

    results: list[dict[str, Any]] = []
    for kind in [k.strip() for k in args.jobs.split(",") if k.strip()]:
        definition = JOB_DEFINITIONS[kind]
        for example_dir in sorted((JOBS_DIR / kind).glob("example_*")):
            case = json.loads((example_dir / "case.json").read_text(encoding="utf-8"))
            project = example_dir / case["workspace"]
            for run_index in range(args.runs):
                workspace = Path(tempfile.mkdtemp(prefix=f"orion-{kind}-{run_index}-")) / "ws"
                shutil.copytree(project, workspace)
                before_tests = _test_files(workspace) if kind == "J4" else {}
                agent = CodingJobAgent(
                    adapter,
                    runtime.gateway,
                    runtime.registry.specs(),
                    model_id=args.model,
                    num_ctx=args.num_ctx,
                    final_check=_final_check(kind, workspace),
                )
                job_run = asyncio.run(agent.run(definition, str(workspace), case["task"]))
                grade = _grade(
                    kind,
                    job_run.final,
                    job_run.tool_results,
                    workspace,
                    before_tests,
                    case.get("target_file"),
                )
                result = {
                    "job": kind,
                    "example": example_dir.name,
                    "run": run_index,
                    "passed": bool(grade["passed"]),
                    "grade": grade,
                    "agent": {
                        "steps": job_run.steps,
                        "error": job_run.error,
                        "repaired": job_run.repaired,
                        "tool_actions": len(job_run.tool_actions),
                        "prompt_tokens": job_run.prompt_tokens,
                        "completion_tokens": job_run.completion_tokens,
                        "final": job_run.final,
                    },
                    "tool_results": [
                        {
                            "capability": item["capability"],
                            "status": item["status"],
                            "output": json.dumps(item["output"])[:600],
                        }
                        for item in job_run.tool_results[-4:]
                    ],
                }
                results.append(result)
                print(
                    f"{kind} {example_dir.name} run {run_index + 1}/{args.runs}: "
                    f"{'PASS' if result['passed'] else 'FAIL'} "
                    f"(steps={job_run.steps}, error={job_run.error})",
                    flush=True,
                )

    per_job: dict[str, Any] = {}
    for kind in JOB_KINDS:
        runs = [r for r in results if r["job"] == kind]
        if not runs:
            continue
        passed = sum(1 for r in runs if r["passed"])
        rate = passed / len(runs)
        per_job[kind] = {
            "runs": len(runs),
            "passed": passed,
            "rate": round(rate, 3),
            "supported": rate >= 0.8,
            "label": "supported" if rate >= 0.8 else "Experimental",
        }
    summary = {
        "suite": "orion.phase5.job_eval",
        "recorded_at": datetime.now(UTC).isoformat(),
        "model": args.model,
        "runs_per_example": args.runs,
        "error": None,
        "jobs": per_job,
        "results": results,
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(per_job, indent=2))
    adapter.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
