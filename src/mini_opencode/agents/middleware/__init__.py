"""Middleware modules for the coding agent."""

from mini_opencode.agents.middleware.memory_middleware import MemoryMiddleware, MemoryState
from mini_opencode.agents.middleware.message_validation import (
    MessageValidationMiddleware,
    fix_incomplete_tool_calls,
)
from mini_opencode.agents.middleware.reflection_middleware import ReflectionMiddleware
from mini_opencode.agents.middleware.stack import (
    build_middleware_stack,
    collect_middleware_tools,
    dispatch_on_context_overflow,
    dispatch_on_error,
)
from mini_opencode.agents.middleware.tool_guard import (
    ToolGuardMiddleware,
    register_builtin_policies,
)
from mini_opencode.agents.middleware.tool_result_offload import (
    ToolResultOffloadMiddleware,
    is_offload_enabled,
)

__all__ = [
    "MemoryMiddleware",
    "MemoryState",
    "MessageValidationMiddleware",
    "fix_incomplete_tool_calls",
    "ReflectionMiddleware",
    "ToolGuardMiddleware",
    "ToolResultOffloadMiddleware",
    "build_middleware_stack",
    "collect_middleware_tools",
    "dispatch_on_context_overflow",
    "dispatch_on_error",
    "is_offload_enabled",
    "register_builtin_policies",
]
