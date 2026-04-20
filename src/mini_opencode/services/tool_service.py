"""Tool service for managing tool-related operations."""

import time
from typing import Dict, Optional, Callable, Any
from langchain.tools import ToolRuntime


class ToolService:
    """Service for managing tool calls and executions."""

    def __init__(self):
        """Initialize the tool service."""
        self._tools: Dict[str, Callable[..., Any]] = {}

    def register_tool(self, name: str, tool_func: Callable[..., Any]) -> None:
        """Register a tool with the service.

        Args:
            name: The name of the tool.
            tool_func: The tool function to register.
        """
        self._tools[name] = tool_func

    def get_tool(self, name: str) -> Optional[Callable[..., Any]]:
        """Get a tool by name.

        Args:
            name: The name of the tool.

        Returns:
            Optional[Callable[..., Any]]: The tool function if found, None otherwise.
        """
        return self._tools.get(name)

    def execute_tool(self, runtime: ToolRuntime, tool_name: str, **kwargs) -> str:
        """Execute a tool with the given arguments.

        Args:
            runtime: The tool runtime context.
            tool_name: The name of the tool to execute.
            **kwargs: Arguments to pass to the tool.

        Returns:
            str: The tool execution result.
        """
        tool_func = self.get_tool(tool_name)
        if not tool_func:
            return f"Error: Tool '{tool_name}' not found."

        start_time = time.monotonic()
        try:
            result = tool_func(runtime, **kwargs)
            latency_ms = (time.monotonic() - start_time) * 1000
            self._record_tool_metrics(tool_name, success=True, latency_ms=latency_ms)
            return str(result)
        except Exception as e:
            latency_ms = (time.monotonic() - start_time) * 1000
            self._record_tool_metrics(
                tool_name, success=False, latency_ms=latency_ms,
                error_type=type(e).__name__,
            )
            return f"Error executing tool '{tool_name}': {str(e)}"

    def list_tools(self) -> list[str]:
        """List all registered tools.

        Returns:
            list[str]: List of tool names.
        """
        return list(self._tools.keys())

    @staticmethod
    def _record_tool_metrics(
        tool_name: str,
        success: bool,
        latency_ms: float,
        error_type: str | None = None,
        blocked: bool = False,
    ) -> None:
        """Record tool call metrics to the evaluation system.

        Args:
            tool_name: Tool name.
            success: Whether the call succeeded.
            latency_ms: Call latency in milliseconds.
            error_type: Error type if failed.
            blocked: Whether blocked by security governor.
        """
        try:
            from mini_opencode.services.evaluation import get_metrics_collector

            collector = get_metrics_collector()
            collector.record_tool_call(
                tool_name=tool_name,
                success=success,
                latency_ms=latency_ms,
                error_type=error_type,
                blocked=blocked,
            )
        except Exception:
            pass  # Metrics recording should not affect tool execution
