"""Pydantic-to-JSON-Schema adapter for LangChain tool parameter constraints.

Extracts JSON Schema from ``BaseTool.args_schema`` (Pydantic v2 models)
and converts it into a format suitable for structured output enforcement.
"""

from __future__ import annotations

import inspect
from typing import Any, get_type_hints

import structlog
from langchain_core.tools import BaseTool

logger = structlog.get_logger(__name__)

_PRIMITIVE_MAP: dict[type, str] = {
    str: "string",
    int: "integer",
    float: "number",
    bool: "boolean",
    list: "array",
    dict: "object",
}


class PydanticSchemaAdapter:
    """Converts Pydantic models to JSON Schema for tool parameter constraints."""

    @staticmethod
    def tool_to_schema(tool: BaseTool) -> dict[str, Any] | None:
        """Extract JSON Schema from a tool's args_schema.

        Returns None if the tool has no Pydantic args_schema and the
        function signature cannot be introspected.

        Args:
            tool: A LangChain BaseTool instance.

        Returns:
            JSON Schema dict, or None if schema cannot be derived.
        """
        # Prefer Pydantic model schema (most accurate)
        if hasattr(tool, "args_schema") and tool.args_schema is not None:
            try:
                return tool.args_schema.model_json_schema()
            except Exception as e:
                logger.debug(
                    "schema_adapter.pydantic_schema_failed",
                    tool_name=tool.name,
                    error=str(e),
                )

        # Fallback: infer from function signature
        if hasattr(tool, "func") and tool.func is not None:
            return PydanticSchemaAdapter._infer_from_signature(tool.func)

        return None

    @staticmethod
    def _infer_from_signature(func: Any) -> dict[str, Any] | None:
        """Infer a basic JSON Schema from a function's type hints."""
        try:
            hints = get_type_hints(func)
        except Exception:
            return None

        sig = inspect.signature(func)
        properties: dict[str, Any] = {}
        required: list[str] = []

        for name, param in sig.parameters.items():
            if name in ("self", "cls", "return"):
                continue
            hint = hints.get(name)
            prop: dict[str, Any] = {}
            if hint is not None:
                prop["type"] = PydanticSchemaAdapter._type_to_json_type(hint)
            else:
                prop["type"] = "string"

            if param.default is inspect.Parameter.empty:
                required.append(name)
            else:
                prop["default"] = param.default

            properties[name] = prop

        if not properties:
            return None

        schema: dict[str, Any] = {"type": "object", "properties": properties}
        if required:
            schema["required"] = required
        return schema

    @staticmethod
    def _type_to_json_type(hint: type) -> str:
        origin = getattr(hint, "__origin__", None)
        if origin is not None:
            hint = origin
        return _PRIMITIVE_MAP.get(hint, "string")

    @staticmethod
    def validate_response(
        schema: dict[str, Any],
        response: dict[str, Any],
    ) -> dict[str, Any]:
        """Validate and coerce a response dict against a schema.

        Applies defaults for missing optional fields and strips extra fields
        not present in the schema.

        Args:
            schema: JSON Schema dict.
            response: Parsed response dict.

        Returns:
            Cleaned dict with defaults applied.
        """
        properties = schema.get("properties", {})
        cleaned: dict[str, Any] = {}

        for prop_name, prop_schema in properties.items():
            if prop_name in response:
                cleaned[prop_name] = response[prop_name]
            elif "default" in prop_schema:
                cleaned[prop_name] = prop_schema["default"]

        return cleaned
