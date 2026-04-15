"""Pydantic schemas for memory management API endpoints."""

from typing import Any

from pydantic import BaseModel, Field


class MemoryAddRequest(BaseModel):
    """Request schema for adding a memory entry.

    Attributes:
        content: The content to store.
        category: Optional category (conversation, task, error, preference, architecture).
        metadata: Optional metadata dictionary.
    """

    content: str = Field(..., min_length=1, description="Content to store")
    category: str | None = Field(
        default=None,
        description="Category: conversation/task/error/preference/architecture",
    )
    metadata: dict[str, Any] = Field(default_factory=dict, description="Metadata")


class MemoryAddResponse(BaseModel):
    """Response schema for adding a memory entry.

    Attributes:
        success: Whether the operation succeeded.
        memory_id: The ID of the created memory.
        message: Status message.
    """

    success: bool
    memory_id: str = ""
    message: str = ""


class MemorySearchRequest(BaseModel):
    """Request schema for searching memories.

    Attributes:
        query: The search query.
        limit: Maximum number of results.
    """

    query: str = Field(..., min_length=1, description="Search query")
    limit: int = Field(default=5, ge=1, le=50, description="Max results")


class MemorySearchResult(BaseModel):
    """A single memory search result.

    Attributes:
        content: The memory content.
        category: The memory category.
        relevance_score: The relevance score.
        created_at: When the memory was created.
    """

    content: str
    category: str = ""
    relevance_score: float = 0.0
    created_at: str = ""


class MemorySearchResponse(BaseModel):
    """Response schema for memory search.

    Attributes:
        results: List of search results.
        total: Total number of results.
    """

    results: list[MemorySearchResult]
    total: int


class MemoryContextRequest(BaseModel):
    """Request schema for getting memory context.

    Attributes:
        query: The query to generate context for.
        max_length: Maximum context length.
    """

    query: str = Field(..., min_length=1, description="Query for context")
    max_length: int = Field(default=2000, description="Max context length")


class MemoryContextResponse(BaseModel):
    """Response schema for memory context.

    Attributes:
        context: The formatted memory context string.
    """

    context: str


class MemoryStatsResponse(BaseModel):
    """Response schema for memory statistics.

    Attributes:
        short_term_count: Number of short-term memories.
        short_term_capacity: Short-term capacity.
        working_count: Number of working memories.
        working_capacity: Working memory capacity.
        long_term_enabled: Whether long-term memory is enabled.
        user_id: The user ID.
    """

    short_term_count: int = 0
    short_term_capacity: int = 100
    working_count: int = 0
    working_capacity: int = 10
    long_term_enabled: bool = False
    user_id: str = "default"
