"""Tool error enhancement middleware.

Enhances failed ToolMessage content with structured error context
so the LLM can better understand and recover from tool failures.
Applied as post-processing in the agent controller — never modifies
successful tool results.
"""

from __future__ import annotations

from langchain_core.messages import ToolMessage

from mini_opencode.config import get_config_section

# Tools that commonly benefit from retry hints
_RETRYABLE_TOOLS = frozenset({
    "bash", "edit", "write", "read", "grep", "web_crawl", "web_search",
})


def is_error_context_enabled() -> bool:
    """Check if tool error context enhancement is enabled."""
    config = get_config_section(["workflow", "tool_retry"])
    if isinstance(config, dict):
        return bool(config.get("error_context", True))
    return True  # Enabled by default


def enhance_tool_error(message: ToolMessage) -> str:
    """Add structured error context to a failed tool message.

    For successful messages, returns content unchanged.
    For error messages, wraps with actionable hints for the LLM.

    Args:
        message: The ToolMessage to potentially enhance.

    Returns:
        The (possibly enhanced) content string.
    """
    if not is_error_context_enabled():
        return str(message.content)

    status = getattr(message, "status", None)
    if status != "error":
        return str(message.content)

    tool_name = getattr(message, "name", "unknown") or "unknown"
    original = str(message.content)

    # Build contextual hint based on tool type
    hint = _get_tool_hint(tool_name)

    return (
        f"[Tool Error: {tool_name}]\n"
        f"{original}\n"
        f"[Hint: {hint}]"
    )


def _get_tool_hint(tool_name: str) -> str:
    """Return a tool-specific recovery hint.

    Args:
        tool_name: Name of the failed tool.

    Returns:
        A human/LLM-readable hint string.
    """
    hints = {
        "bash": (
            "Check the command syntax and arguments. "
            "If the command failed, try a different approach or check file paths."
        ),
        "edit": (
            "Verify old_str matches exactly (including whitespace). "
            "Try providing more surrounding context to make old_str unique."
        ),
        "write": (
            "Check that the path is valid and absolute. "
            "Ensure you have permission to write to the directory."
        ),
        "read": (
            "Verify the file path exists and is absolute. "
            "Check for typos in the path."
        ),
        "grep": (
            "Verify the pattern is a valid regex. "
            "Try a simpler pattern or check the search path."
        ),
        "web_crawl": (
            "Check the URL is valid and accessible. "
            "Try a different URL or use web_search instead."
        ),
        "web_search": (
            "Check the search query. "
            "Try rephrasing or simplifying the query."
        ),
    }

    default_hint = (
        "Check arguments and retry. "
        "If the error persists, try an alternative approach."
    )
    return hints.get(tool_name, default_hint)
