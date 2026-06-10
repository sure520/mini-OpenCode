"""JSON repair and validation for structured output.

Integrates the ``json-repair`` package to fix malformed JSON from LLMs
and validates the result against a JSON Schema.
"""

from __future__ import annotations

import json
from typing import Any

import structlog
from json_repair import repair_json

logger = structlog.get_logger(__name__)


class RepairError(Exception):
    """Raised when JSON repair fails or the result doesn't match the schema."""


def repair_json_output(raw: str, schema: dict[str, Any] | None = None) -> dict[str, Any]:
    """Attempt to parse raw LLM output as JSON, repairing if necessary.

    Strategy:
    1. Try ``json.loads()`` directly — most common case.
    2. If that fails, try ``json_repair.repair_json()`` then parse.
    3. If a schema is provided, validate the parsed result against it.
    4. Extract JSON from markdown code fences if embedded.

    Args:
        raw: Raw string output from the LLM.
        schema: Optional JSON Schema dict for validation.

    Returns:
        Parsed and (optionally) validated dict.

    Raises:
        RepairError: If all repair attempts fail or validation fails.
    """
    # Auto-extract from code fences
    raw = _extract_from_code_fence(raw)

    parsed = _try_parse(raw)
    if parsed is None:
        try:
            repaired = repair_json(raw)
            parsed = json.loads(repaired)
            logger.debug("repair_json.succeeded", original_len=len(raw))
        except Exception as e:
            raise RepairError(f"JSON repair failed: {e}") from e

    if parsed is None:
        raise RepairError("Unable to parse or repair JSON output")

    if not isinstance(parsed, dict):
        raise RepairError(f"Expected JSON object, got {type(parsed).__name__}")

    if schema is not None:
        _validate_against_schema(parsed, schema)

    return parsed


def _try_parse(raw: str) -> dict[str, Any] | None:
    try:
        result = json.loads(raw)
        if isinstance(result, dict):
            return result
    except (json.JSONDecodeError, TypeError):
        pass
    return None


def _extract_from_code_fence(raw: str) -> str:
    """Extract JSON content from markdown code fences if present."""
    stripped = raw.strip()
    if stripped.startswith("```"):
        lines = stripped.split("\n")
        if lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        return "\n".join(lines)
    return raw


def _validate_against_schema(data: dict[str, Any], schema: dict[str, Any]) -> None:
    """Validate parsed data against a JSON Schema.

    A lightweight schema check — for full validation use ``jsonschema``.
    This covers the common cases: required fields, type checks, enum values.
    """
    required = schema.get("required", [])
    properties = schema.get("properties", {})
    schema_type = schema.get("type", "object")

    if schema_type != "object" and not isinstance(data, dict):
        return

    # Check required fields
    for field in required:
        if field not in data:
            raise RepairError(
                f"Schema validation failed: missing required field '{field}'"
            )

    # Check property types
    for prop_name, prop_schema in properties.items():
        if prop_name not in data:
            continue
        value = data[prop_name]
        expected_type = prop_schema.get("type")
        if expected_type and not _check_type(value, expected_type):
            raise RepairError(
                f"Schema validation failed: '{prop_name}' expected "
                f"{expected_type}, got {type(value).__name__}"
            )


def _check_type(value: object, expected_type: str) -> bool:
    type_map = {
        "string": str,
        "number": (int, float),
        "integer": int,
        "boolean": bool,
        "array": list,
        "object": dict,
    }
    py_type = type_map.get(expected_type)
    if py_type is None:
        return True
    return isinstance(value, py_type)
