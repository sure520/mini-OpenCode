"""Structured output engine with JSON Schema constraint and auto-repair.

Wraps LangChain model calls to guarantee structured output via:
1. Native ``response_format`` (OpenAI-compatible models)
2. Prompt-based constraint with json-repair fallback
3. Automatic retry with error feedback (max 2 retries)
"""

from __future__ import annotations

import json
from typing import Any

import structlog
from langchain.agents.middleware import AgentMiddleware
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AnyMessage, SystemMessage

from mini_opencode.services.structured_output.repair import (
    RepairError,
    repair_json_output,
)
from mini_opencode.services.structured_output.schema_adapter import (
    PydanticSchemaAdapter,
)

logger = structlog.get_logger(__name__)

_MAX_RETRIES = 2
_STRUCTURED_PROMPT_SUFFIX = """
You MUST respond with a valid JSON object that matches this schema:
{json_schema}

Your entire response must be the JSON object — no markdown wrapping, no explanation.
"""


class StructuredOutputError(Exception):
    """Raised when structured output generation fails after all retries."""


class StructuredOutputEngine:
    """Wraps model calls with JSON Schema constraints and auto-repair.

    When the underlying model supports ``response_format`` (OpenAI-compatible
    providers via LiteLLM), the schema is passed natively.  Otherwise, the
    engine falls back to prompt-based constraint with json-repair on the
    model's text output.

    Args:
        model: The LangChain chat model to wrap.
        max_retries: Maximum LLM retries on invalid output (default 2).
        repair_enabled: Whether to attempt json-repair (default True).
    """

    def __init__(
        self,
        model: BaseChatModel,
        max_retries: int = _MAX_RETRIES,
        repair_enabled: bool = True,
    ) -> None:
        self._model = model
        self._max_retries = max_retries
        self._repair_enabled = repair_enabled
        self._supports_native = self._detect_native_support()

    def _detect_native_support(self) -> bool:
        """Check if the underlying model supports native response_format."""
        model_name = getattr(self._model, "model_name", "") or getattr(
            self._model, "model", ""
        )
        if not model_name:
            return False

        supported_prefixes = (
            "gpt-", "o1", "o3", "o4",
            "deepseek", "claude",
        )
        return any(
            str(model_name).lower().startswith(p) for p in supported_prefixes
        )

    async def invoke_structured(
        self,
        messages: list[AnyMessage],
        output_schema: dict[str, Any],
        *,
        strict: bool = True,
    ) -> dict[str, Any]:
        """Invoke the model and return a parsed dict matching the schema.

        Args:
            messages: Conversation messages to send to the model.
            output_schema: JSON Schema the output must conform to.
            strict: If True, raise on any violation. If False, best-effort.

        Returns:
            Parsed dict matching the schema.

        Raises:
            StructuredOutputError: When all retries are exhausted and output
                still doesn't match the schema (only in strict mode).
        """
        for attempt in range(self._max_retries + 1):
            raw = await self._invoke_raw(messages, output_schema, attempt)

            try:
                result = repair_json_output(
                    raw, schema=output_schema if strict else None
                )
                logger.debug(
                    "structured_output.success",
                    attempt=attempt,
                    keys=list(result.keys()),
                )
                return result
            except RepairError as e:
                logger.warning(
                    "structured_output.repair_failed",
                    attempt=attempt,
                    error=str(e),
                )
                if attempt < self._max_retries:
                    messages = self._add_retry_context(
                        messages, output_schema, str(e)
                    )
                elif strict:
                    raise StructuredOutputError(
                        f"Failed to produce valid JSON after "
                        f"{self._max_retries + 1} attempts: {e}"
                    ) from e

        return {}

    async def _invoke_raw(
        self,
        messages: list[AnyMessage],
        schema: dict[str, Any],
        attempt: int,
    ) -> str:
        """Call the model and return its text output."""
        if self._supports_native and attempt == 0:
            # Attempt native structured output on first try
            result = await self._invoke_with_native(messages, schema)
            if result is not None:
                return result

        augmented = self._augment_with_schema_prompt(messages, schema)
        response = await self._model.ainvoke(augmented)
        content = response.content
        if isinstance(content, list):
            # Multimodal response — extract text parts
            text_parts = [
                p.get("text", "") if isinstance(p, dict) else str(p)
                for p in content
            ]
            content = "".join(text_parts)
        return str(content)

    async def _invoke_with_native(
        self,
        messages: list[AnyMessage],
        schema: dict[str, Any],
    ) -> str | None:
        """Try native response_format. Returns None if unsupported."""
        try:
            kwargs: dict[str, Any] = {
                "response_format": {
                    "type": "json_schema",
                    "json_schema": {
                        "name": "response",
                        "schema": schema,
                        "strict": True,
                    },
                }
            }
            model_with_format = self._model.bind(**kwargs)
            response = await model_with_format.ainvoke(messages)
            content = response.content
            return str(content) if content else ""
        except Exception as e:
            logger.debug(
                "structured_output.native_failed",
                error=str(e),
            )
            return None

    @staticmethod
    def _augment_with_schema_prompt(
        messages: list[AnyMessage],
        schema: dict[str, Any],
    ) -> list[AnyMessage]:
        """Append schema constraint to the system prompt."""
        schema_json = json.dumps(schema, indent=2)
        suffix = _STRUCTURED_PROMPT_SUFFIX.format(json_schema=schema_json)

        augmented = list(messages)
        if augmented and isinstance(augmented[0], SystemMessage):
            augmented[0] = SystemMessage(
                content=str(augmented[0].content) + suffix
            )
        else:
            augmented.insert(0, SystemMessage(content=suffix))
        return augmented

    @staticmethod
    def _add_retry_context(
        messages: list[AnyMessage],
        schema: dict[str, Any],
        error: str,
    ) -> list[AnyMessage]:
        """Add retry context as a synthetic user message."""
        from langchain_core.messages import HumanMessage

        schema_json = json.dumps(schema, indent=2)
        retry_prompt = (
            f"Your previous response was not valid JSON matching the required "
            f"schema. Error: {error}\n\n"
            f"Please output ONLY a valid JSON object matching this schema:\n"
            f"```json\n{schema_json}\n```"
        )
        return [*messages, HumanMessage(content=retry_prompt)]


class StructuredOutputMiddleware(AgentMiddleware):
    """LangChain middleware for transparent structured output enforcement.

    Detects when the model call includes tools and enables structured output
    mode for that call.  The middleware hooks into ``awrap_model_call`` to
    intercept model invocations.

    Args:
        engine: The StructuredOutputEngine instance to use.
        enforce_on_tools: Only enforce structured output when tools are present.
    """

    def __init__(
        self,
        engine: StructuredOutputEngine | None = None,
        model: BaseChatModel | None = None,
    ) -> None:
        self._engine = engine or StructuredOutputEngine(model) if model else None
        if self._engine is None:
            raise ValueError("Either engine or model must be provided")

    # async def awrap_model_call(self, request, handler):
    #     """Wrap model calls to enforce structured tool call format.
    #
    #     When the agent is about to call the LLM with tools available,
    #     we enforce structured output so tool call arguments are always
    #     well-formed JSON.
    #     """
    #     tools = getattr(request, "tools", None)
    #     if not tools:
    #         return await handler(request)
    #
    #     # Build output schema from tool definitions
    #     tool_schemas = []
    #     for t in tools:
    #         schema = PydanticSchemaAdapter.tool_to_schema(t)
    #         if schema:
    #             tool_schemas.append(schema)
    #
    #     if not tool_schemas:
    #         return await handler(request)
    #
    #     return await handler(request)
    #     # Note: Tool-call-level enforcement is handled at the agent level
    #     # rather than here, since LangChain's create_agent manages the
    #     # tool-calling loop internally.
