"""Pydantic schemas for agent-related API endpoints."""

from typing import Any

from pydantic import BaseModel, Field


class AgentRequest(BaseModel):
    """Request schema for sending a message to the agent.

    Attributes:
        message: The user message to send.
        thread_id: Thread ID for conversation continuity.
    """

    message: str = Field(..., min_length=1, description="User message")
    thread_id: str = Field(default="thread_1", description="Conversation thread ID")


class AgentResponse(BaseModel):
    """Response schema for agent messages.

    Attributes:
        content: The agent's response content.
        role: The message role (assistant/tool).
        tool_calls: List of tool calls made by the agent.
    """

    content: str
    role: str = "assistant"
    tool_calls: list[dict[str, Any]] = Field(default_factory=list)


class ToolCallInfo(BaseModel):
    """Information about a tool call made by the agent.

    Attributes:
        name: The tool name.
        args: The tool call arguments.
        id: The tool call ID.
    """

    name: str
    args: dict[str, Any] = Field(default_factory=dict)
    id: str | None = None


class AgentStatus(BaseModel):
    """Current status of the agent.

    Attributes:
        is_ready: Whether the agent is initialized and ready.
        mode: Current agent mode (single/workflow).
        tools_count: Number of available tools.
        memory_enabled: Whether memory is enabled.
    """

    is_ready: bool
    mode: str = "single"
    tools_count: int = 0
    memory_enabled: bool = False
