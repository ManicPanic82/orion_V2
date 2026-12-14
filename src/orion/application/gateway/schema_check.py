"""Minimal JSON-Schema validation for capability arguments.

The gateway validates arguments against the capability's ``input_schema``
before persisting an intent. This deliberately implements the subset Orion
schemas use (type, required, properties, additionalProperties, enum, items,
minimum/maximum) rather than adding a dependency; unknown keywords are
ignored, not silently treated as valid.
"""

from __future__ import annotations

from typing import Any

_TYPE_CHECKS: dict[str, tuple[type, ...]] = {
    "object": (dict,),
    "array": (list,),
    "string": (str,),
    "integer": (int,),
    "number": (int, float),
    "boolean": (bool,),
    "null": (type(None),),
}


class SchemaError(ValueError):
    """Raised when arguments do not match the capability input schema."""


def validate_arguments(schema: dict[str, Any], value: Any, path: str = "args") -> None:
    expected = schema.get("type")
    if expected is not None:
        check = _TYPE_CHECKS.get(str(expected))
        if check is None:
            raise SchemaError(f"{path}: unsupported schema type {expected!r}")
        if expected == "integer" and isinstance(value, bool):
            raise SchemaError(f"{path}: expected integer, got boolean")
        if not isinstance(value, check):
            raise SchemaError(f"{path}: expected {expected}, got {type(value).__name__}")
    if "enum" in schema and value not in schema["enum"]:
        raise SchemaError(f"{path}: {value!r} not in {schema['enum']!r}")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            raise SchemaError(f"{path}: {value} < minimum {schema['minimum']}")
        if "maximum" in schema and value > schema["maximum"]:
            raise SchemaError(f"{path}: {value} > maximum {schema['maximum']}")
    if isinstance(value, dict):
        properties = schema.get("properties", {})
        for required in schema.get("required", []):
            if required not in value:
                raise SchemaError(f"{path}: missing required property {required!r}")
        for key, item in value.items():
            if key in properties:
                validate_arguments(properties[key], item, f"{path}.{key}")
            elif schema.get("additionalProperties", True) is False:
                raise SchemaError(f"{path}: unexpected property {key!r}")
    if isinstance(value, list) and "items" in schema:
        for index, item in enumerate(value):
            validate_arguments(schema["items"], item, f"{path}[{index}]")
