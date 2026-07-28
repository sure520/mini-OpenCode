"""Tests for the structured output engine."""

import json

import pytest

from mini_opencode.services.structured_output.repair import (
    RepairError,
    repair_json_output,
)
from mini_opencode.services.structured_output.schema_adapter import (
    PydanticSchemaAdapter,
)


class TestRepairJsonOutput:
    def test_valid_json_passes_through(self) -> None:
        result = repair_json_output('{"key": "value", "num": 42}')
        assert result == {"key": "value", "num": 42}

    def test_repairs_trailing_comma(self) -> None:
        result = repair_json_output('{"key": "value",}')
        assert result == {"key": "value"}

    def test_repairs_missing_quotes(self) -> None:
        result = repair_json_output("{key: value}")
        assert "key" in result
        assert result["key"] == "value"

    def test_extracts_from_code_fence(self) -> None:
        raw = '```json\n{"key": "value"}\n```'
        result = repair_json_output(raw)
        assert result == {"key": "value"}

    def test_raises_on_unrepairable(self) -> None:
        with pytest.raises(RepairError):
            repair_json_output("not json at all {{{")

    def test_validates_required_fields(self) -> None:
        schema = {
            "type": "object",
            "properties": {"name": {"type": "string"}},
            "required": ["name"],
        }
        with pytest.raises(RepairError, match="missing required field"):
            repair_json_output('{"other": 1}', schema=schema)

    def test_validates_types(self) -> None:
        schema = {
            "type": "object",
            "properties": {"count": {"type": "integer"}},
        }
        with pytest.raises(RepairError, match="expected integer"):
            repair_json_output('{"count": "not_a_number"}', schema=schema)

    def test_passes_valid_schema(self) -> None:
        schema = {
            "type": "object",
            "properties": {"name": {"type": "string"}, "age": {"type": "integer"}},
            "required": ["name"],
        }
        result = repair_json_output('{"name": "Alice", "age": 30}', schema=schema)
        assert result == {"name": "Alice", "age": 30}

    def test_repairs_truncated_json(self) -> None:
        result = repair_json_output('{"key": "val')
        assert result == {"key": "val"}


class TestPydanticSchemaAdapter:
    def test_infer_from_signature(self) -> None:
        def my_tool(path: str, content: str, mode: str = "w") -> str:
            """Write content to a file."""
            ...

        schema = PydanticSchemaAdapter._infer_from_signature(my_tool)
        assert schema is not None
        assert schema["type"] == "object"
        assert "path" in schema["properties"]
        assert "content" in schema["properties"]
        assert "mode" in schema["properties"]
        assert "path" in schema["required"]
        assert "mode" not in schema["required"]

    def test_infer_skips_self(self) -> None:
        class Tool:
            def run(self, query: str) -> str: ...

        schema = PydanticSchemaAdapter._infer_from_signature(Tool.run)
        assert schema is not None
        assert "self" not in schema["properties"]

    def test_validate_response_applies_defaults(self) -> None:
        schema = {
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "count": {"type": "integer", "default": 0},
            },
        }
        result = PydanticSchemaAdapter.validate_response(
            schema, {"name": "test"}
        )
        assert result == {"name": "test", "count": 0}

    def test_validate_response_strips_extra(self) -> None:
        schema = {
            "type": "object",
            "properties": {"name": {"type": "string"}},
        }
        result = PydanticSchemaAdapter.validate_response(
            schema, {"name": "test", "extra": "should_be_removed"}
        )
        assert result == {"name": "test"}
        assert "extra" not in result

    def test_empty_func_returns_none(self) -> None:
        def empty() -> None: ...

        schema = PydanticSchemaAdapter._infer_from_signature(empty)
        assert schema is None


class TestStructuredOutputEngine:
    @pytest.mark.asyncio
    async def test_native_support_detection(self) -> None:
        from unittest.mock import AsyncMock, MagicMock

        from mini_opencode.services.structured_output.engine import (
            StructuredOutputEngine,
        )

        mock_model = MagicMock()
        mock_model.model_name = "gpt-4o"
        mock_model.ainvoke = AsyncMock(return_value=MagicMock(content="{}"))

        engine = StructuredOutputEngine(mock_model)
        assert engine._supports_native is True

    @pytest.mark.asyncio
    async def test_invoke_structured_basic(self) -> None:
        from unittest.mock import AsyncMock, MagicMock

        from mini_opencode.services.structured_output.engine import (
            StructuredOutputEngine,
        )
        from langchain_core.messages import HumanMessage

        mock_model = MagicMock()
        mock_model.model_name = "gpt-4o"
        mock_model.ainvoke = AsyncMock(
            return_value=MagicMock(content='{"name": "test", "count": 42}')
        )

        engine = StructuredOutputEngine(mock_model, repair_enabled=False)
        schema = {
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "count": {"type": "integer"},
            },
        }

        result = await engine.invoke_structured(
            [HumanMessage(content="test prompt")], schema
        )
        assert result == {"name": "test", "count": 42}

    @pytest.mark.asyncio
    async def test_retry_on_invalid_with_repair(self) -> None:
        from unittest.mock import AsyncMock, MagicMock

        from mini_opencode.services.structured_output.engine import (
            StructuredOutputEngine,
        )
        from langchain_core.messages import HumanMessage

        mock_model = MagicMock()
        mock_model.model_name = "gpt-4o"
        # First call returns bad JSON, second returns valid
        mock_model.ainvoke = AsyncMock(
            side_effect=[
                MagicMock(content="not json at all"),
                MagicMock(content='{"fixed": true}'),
            ]
        )

        engine = StructuredOutputEngine(mock_model, max_retries=1)
        schema = {"type": "object", "properties": {"fixed": {"type": "boolean"}}}

        result = await engine.invoke_structured(
            [HumanMessage(content="test")], schema
        )
        assert result == {"fixed": True}
        assert mock_model.ainvoke.call_count == 2
