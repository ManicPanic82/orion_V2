"""Capability argument schema validation (subset used by Orion schemas)."""

from __future__ import annotations

import pytest

from orion.application.gateway.schema_check import SchemaError, validate_arguments

pytestmark = pytest.mark.unit

SCHEMA = {
    "type": "object",
    "properties": {
        "path": {"type": "string"},
        "max_depth": {"type": "integer", "minimum": 1, "maximum": 10},
        "mode": {"type": "string", "enum": ["fast", "full"]},
        "tags": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["path"],
    "additionalProperties": False,
}


def test_valid_arguments_pass():
    validate_arguments(SCHEMA, {"path": "F:\\x", "max_depth": 3, "mode": "fast", "tags": ["a"]})


@pytest.mark.parametrize(
    ("args", "match"),
    [
        ({}, "missing required property 'path'"),
        ({"path": 5}, "args.path: expected string"),
        ({"path": "x", "max_depth": "3"}, "args.max_depth: expected integer"),
        ({"path": "x", "max_depth": True}, "expected integer, got boolean"),
        ({"path": "x", "max_depth": 0}, "minimum"),
        ({"path": "x", "max_depth": 11}, "maximum"),
        ({"path": "x", "mode": "slow"}, "not in"),
        ({"path": "x", "tags": ["a", 2]}, r"args.tags\[1\]: expected string"),
        ({"path": "x", "bogus": 1}, "unexpected property 'bogus'"),
    ],
)
def test_invalid_arguments_rejected(args: dict, match: str):
    with pytest.raises(SchemaError, match=match):
        validate_arguments(SCHEMA, args)


def test_empty_schema_accepts_anything():
    validate_arguments({}, {"anything": [1, 2, 3]})


def test_unsupported_type_is_an_error_not_a_pass():
    with pytest.raises(SchemaError, match="unsupported schema type"):
        validate_arguments({"type": "tuple"}, ())
