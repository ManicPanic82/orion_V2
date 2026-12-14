"""Model-driven coding-job agent loop (Phase 5).

One bounded loop per coding job (J1-J5):

1. the model sees only the job's allowed capability schemas;
2. a tool call is dispatched through the Action Gateway (never directly)
   and its host-verified result is fed back as a tool message;
3. a plain answer is parsed as JSON and validated against the job's
   output schema - exactly one repair is allowed, then the job fails;
4. the loop is bounded by ``max_steps`` and never trusts prose.

Grading happens afterwards with the host verifiers (verifiers/jobs.py);
this loop only produces the transcript + final structured answer.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from orion.application.cognitive.context_budget import ContextBudget
from orion.application.cognitive.request_builder import HistoryTurn, build_request
from orion.application.gateway.action_gateway import ActionGateway
from orion.application.gateway.schema_check import SchemaError, validate_arguments
from orion.application.ports.model import ModelProvider, ModelRequest
from orion.domain.models import CapabilitySpec
from orion.shared.enums import SourceLabel


@dataclass(frozen=True)
class JobDefinition:
    kind: str  # J1 | J2 | J3 | J4 | J5
    objective: str
    allowed_capabilities: tuple[str, ...] = ()
    output_schema: dict[str, Any] = field(default_factory=dict)
    max_steps: int = 6
    hint: str = ""


@dataclass
class JobRun:
    kind: str
    steps: int = 0
    final: dict[str, Any] | None = None
    error: str | None = None
    tool_actions: list[str] = field(default_factory=list)
    tool_results: list[dict[str, Any]] = field(default_factory=list)
    prompt_tokens: int = 0
    completion_tokens: int = 0
    repaired: bool = False


def tool_from_spec(spec: CapabilitySpec) -> dict[str, Any]:
    return {
        "type": "function",
        "function": {
            "name": spec.id,
            "description": spec.description,
            "parameters": spec.input_schema,
        },
    }


def _extract_json(text: str) -> dict[str, Any] | None:
    text = text.strip()
    if not text:
        return None
    candidates = [text]
    first, last = text.find("{"), text.rfind("}")
    if 0 <= first < last:
        candidates.append(text[first : last + 1])
    for candidate in candidates:
        try:
            parsed = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if isinstance(parsed, dict):
            return parsed
    return None


def _system_prompt(job: JobDefinition) -> str:
    schema = json.dumps(job.output_schema, sort_keys=True) if job.output_schema else "{}"
    return (
        f"You are Orion running coding job {job.kind}: {job.objective}. "
        "Use the provided tools when you need facts from the computer; the host "
        "executes them and returns real results. When you are done, reply with "
        "ONLY a JSON object matching this schema - no prose, no markdown:\n"
        f"{schema}\n"
        "Never claim a result the tool output does not show."
        + (f"\n{job.hint}" if job.hint else "")
    )


class CodingJobAgent:
    def __init__(
        self,
        model: ModelProvider,
        gateway: ActionGateway,
        specs: dict[str, CapabilitySpec],
        *,
        model_id: str = "orion-heretic-q4km",
        num_ctx: int = 8192,
        temperature: float = 0.0,
        max_prompt_steps: int = 6,
        final_check: Callable[[dict[str, Any]], str | None] | None = None,
    ) -> None:
        self.model = model
        self.gateway = gateway
        self.specs = specs
        self.model_id = model_id
        self.num_ctx = num_ctx
        self.temperature = temperature
        self.max_prompt_steps = max_prompt_steps
        # Host-side semantic check of the final answer; returns an error text
        # to give the model one chance to repair, or None when acceptable.
        self.final_check = final_check

    async def run(self, job: JobDefinition, workspace: str, task_text: str) -> JobRun:
        run = JobRun(kind=job.kind)
        tools = tuple(
            tool_from_spec(self.specs[cid]) for cid in job.allowed_capabilities if cid in self.specs
        )
        history: list[HistoryTurn] = []
        budget = ContextBudget.for_context(self.num_ctx)
        user_message = f"{task_text}\n\nWorkspace: {workspace}"
        repaired = False

        constrained = False
        tool_calls_made = 0
        seen_calls: set[str] = set()
        max_tool_calls = 2  # then the model must answer
        for step in range(1, job.max_steps + 1):
            run.steps = step
            request = build_request(
                request_id=f"{job.kind}-{step}",
                model_id=self.model_id,
                system_prompt=_system_prompt(job),
                history=history,
                user_message=user_message,
                budget=budget,
                num_ctx=self.num_ctx,
                # The repair/final ask is a pure JSON generation: no tools and
                # Ollama's structured-output grammar constrains it to the schema.
                tools=() if constrained else tools,
                temperature=self.temperature,
                response_format=job.output_schema if constrained else None,
                deadline_ms=120_000,
            )
            try:
                text, calls, usage = await self._stream(request)
            except RuntimeError as exc:
                run.error = f"model error: {exc}"
                return run
            run.prompt_tokens += usage.get("prompt_tokens") or 0
            run.completion_tokens += usage.get("completion_tokens") or 0

            if calls:
                call = calls[0]
                name = str(call.get("name", ""))
                arguments = call.get("arguments") or {}
                tool_calls_made += 1
                signature = json.dumps([name, arguments], sort_keys=True)
                duplicate = signature in seen_calls
                seen_calls.add(signature)
                if name not in self.specs or name not in job.allowed_capabilities:
                    history.extend(
                        [
                            HistoryTurn(role="assistant", content=f"tool_call {name}"),
                            HistoryTurn(
                                role="tool",
                                content=f"ERROR: tool {name!r} is not available for this job",
                                source=SourceLabel.HOST,
                            ),
                        ]
                    )
                    continue
                dispatch = self.gateway.dispatch(
                    task_id=f"job_{job.kind}",
                    capability_id=name,
                    args=dict(arguments),
                    target=str(arguments.get("path") or "") or None,
                )
                run.tool_actions.append(dispatch.record_id)
                run.tool_results.append(
                    {"capability": name, "status": dispatch.status.value, "output": dispatch.output}
                )
                history.extend(
                    [
                        HistoryTurn(
                            role="assistant",
                            content=f"called {name} with {json.dumps(arguments, sort_keys=True)}",
                        ),
                        HistoryTurn(
                            role="tool",
                            content=json.dumps(
                                {
                                    "status": dispatch.status.value,
                                    "output": dispatch.output,
                                    "evidence": (
                                        {
                                            "exit_code": dispatch.evidence.exit_code,
                                            "error": dispatch.evidence.error,
                                        }
                                        if dispatch.evidence
                                        else None
                                    ),
                                },
                                sort_keys=True,
                            ),
                            source=SourceLabel.TOOL_OUTPUT,
                        ),
                    ]
                )
                if tool_calls_made >= max_tool_calls or duplicate:
                    constrained = True
                    history.append(
                        HistoryTurn(
                            role="user",
                            content=(
                                "You have enough information. Reply now with ONLY the "
                                "final JSON object matching the schema."
                            ),
                        )
                    )
                continue

            final = _extract_json(text)
            reason = ""
            if final is None:
                reason = "the answer was not a JSON object"
            elif job.output_schema:
                try:
                    validate_arguments(job.output_schema, final, path="answer")
                except SchemaError as exc:
                    reason = str(exc)
                    final = None
            if final is not None:
                semantic_error = self.final_check(final) if self.final_check else None
                if semantic_error is None:
                    run.final = final
                    return run
                reason = semantic_error
                final = None
            if repaired:
                run.error = f"invalid output after one repair: {reason}"
                return run
            repaired = True
            constrained = True
            run.repaired = True
            history.extend(
                [
                    HistoryTurn(role="assistant", content=text[:4000]),
                    HistoryTurn(
                        role="user",
                        content=(
                            f"That answer was invalid ({reason}). Reply with ONLY a "
                            "JSON object matching the required schema."
                        ),
                    ),
                ]
            )

        run.error = "max_steps reached without a valid final answer"
        return run

    async def _stream(
        self, request: ModelRequest
    ) -> tuple[str, list[dict[str, Any]], dict[str, Any]]:
        text_parts: list[str] = []
        calls: list[dict[str, Any]] = []
        usage: dict[str, Any] = {}
        async for chunk in self.model.generate(request):
            if chunk.kind == "delta":
                text_parts.append(chunk.text)
            elif chunk.kind == "tool_call":
                calls.append(chunk.tool_call or {})
            elif chunk.kind == "usage":
                usage = {
                    "prompt_tokens": chunk.prompt_tokens,
                    "completion_tokens": chunk.completion_tokens,
                }
            elif chunk.kind == "error":
                raise RuntimeError(chunk.text or "model error")
        return "".join(text_parts), calls, usage
