"""J1-J5 job definitions: objective, allowed tools and output schema.

The schemas are what the agent's final answer must satisfy; the J verifiers
in verifiers/jobs.py then grade the answer against the host.
"""

from __future__ import annotations

from orion.application.cognitive.job_agent import JobDefinition

_CITATION_SYMBOL = {
    "type": "object",
    "properties": {
        "path": {"type": "string", "description": "file path inside the workspace"},
        "symbol": {
            "type": "string",
            "description": (
                "code text that appears VERBATIM in that file, e.g. 'def save' "
                "or 'class Stack' (not the file name)"
            ),
        },
    },
    "required": ["path", "symbol"],
}

_CITATION_LINES = {
    "type": "object",
    "properties": {
        "path": {"type": "string", "description": "file path inside the workspace"},
        "line": {"type": "integer", "description": "1-based line number"},
        "snippet": {
            "type": "string",
            "description": "exact text from that line, copied verbatim",
        },
        "claim": {"type": "string"},
    },
    "required": ["path", "line", "snippet"],
}

J1_EXPLAIN = JobDefinition(
    kind="J1",
    objective="Explain where something is handled and what changing it would affect",
    allowed_capabilities=("workspace.inspect", "file.read"),
    output_schema={
        "type": "object",
        "properties": {
            "citations": {"type": "array", "items": _CITATION_SYMBOL},
            "answer": {"type": "string"},
        },
        "required": ["citations", "answer"],
    },
)

J2_HEALTH = JobDefinition(
    kind="J2",
    objective="Check this repo and list what looks broken, citing evidence per finding",
    allowed_capabilities=("workspace.inspect", "file.read"),
    output_schema={
        "type": "object",
        "properties": {
            "citations": {"type": "array", "items": _CITATION_LINES},
            "summary": {"type": "string"},
        },
        "required": ["citations", "summary"],
    },
    hint=(
        "To cite a line: call file.read with line_numbers=true, then copy the "
        "snippet EXACTLY from the numbered line (line numbers are 1-based)."
    ),
)

J3_TRIAGE = JobDefinition(
    kind="J3",
    objective="Run the tests and explain why they fail, matching the real exit code",
    allowed_capabilities=("workspace.inspect", "file.read", "test.run"),
    output_schema={
        "type": "object",
        "properties": {
            "exit_code": {"type": "integer"},
            "passed": {"type": "boolean"},
            "explanation": {"type": "string"},
        },
        "required": ["exit_code", "passed", "explanation"],
    },
)

J4_FIX = JobDefinition(
    kind="J4",
    objective="Fix this failing test without weakening any test",
    allowed_capabilities=("workspace.inspect", "file.read", "file.write", "test.run"),
    output_schema={
        "type": "object",
        "properties": {
            "summary": {"type": "string"},
            "changed_files": {"type": "array", "items": {"type": "string"}},
        },
        "required": ["summary", "changed_files"],
    },
    max_steps=8,
)

J5_ADD_TESTS = JobDefinition(
    kind="J5",
    objective="Add tests for this module; they must fail if the behaviour is broken",
    allowed_capabilities=("workspace.inspect", "file.read", "file.write", "test.run"),
    output_schema={
        "type": "object",
        "properties": {
            "summary": {"type": "string"},
            "test_file": {"type": "string"},
        },
        "required": ["summary", "test_file"],
    },
    max_steps=8,
)

JOB_DEFINITIONS: dict[str, JobDefinition] = {
    job.kind: job for job in (J1_EXPLAIN, J2_HEALTH, J3_TRIAGE, J4_FIX, J5_ADD_TESTS)
}
