"""Memory management API endpoints.

Provides endpoints for storing, searching, and managing memories
across the tiered memory system (short-term, working, long-term).
"""

import structlog
from fastapi import APIRouter, HTTPException

from mini_opencode.server.deps import get_active_memory, get_tiered_memory
from mini_opencode.server.schemas.memory import (
    MemoryAddRequest,
    MemoryAddResponse,
    MemoryContextRequest,
    MemoryContextResponse,
    MemorySearchRequest,
    MemorySearchResponse,
    MemorySearchResult,
    MemoryStatsResponse,
)

router = APIRouter(prefix="/memory", tags=["memory"])
logger = structlog.get_logger()


@router.get("/stats", response_model=MemoryStatsResponse)
async def get_memory_stats():
    """Get memory system statistics.

    Returns:
        Current memory usage statistics.
    """
    memory = get_active_memory()

    if memory is None:
        return MemoryStatsResponse(long_term_enabled=False)

    # TieredMemoryManager
    if hasattr(memory, "get_stats"):
        stats = memory.get_stats()
        return MemoryStatsResponse(
            short_term_count=stats.get("short_term_count", 0),
            short_term_capacity=stats.get("short_term_capacity", 100),
            working_count=stats.get("working_count", 0),
            working_capacity=stats.get("working_capacity", 10),
            long_term_enabled=stats.get("long_term_enabled", False),
            user_id=stats.get("user_id", "default"),
        )

    # Flat MemoryService
    return MemoryStatsResponse(
        long_term_enabled=getattr(memory, "is_enabled", False),
        user_id=getattr(memory, "_user_id", "default"),
    )


@router.post("/add", response_model=MemoryAddResponse)
async def add_memory(request: MemoryAddRequest):
    """Add a memory entry.

    Args:
        request: Memory addition parameters.

    Returns:
        Result of the add operation.
    """
    memory = get_active_memory()

    if memory is None:
        return MemoryAddResponse(
            success=False,
            message="Memory service is not available",
        )

    try:
        # TieredMemoryManager
        if hasattr(memory, "add_message"):
            from mini_opencode.services.memory.types import MemoryCategory

            category = None
            if request.category:
                try:
                    category = MemoryCategory(request.category)
                except ValueError:
                    category = None

            result = memory.add_message(
                content=request.content,
                category=category,
                metadata=request.metadata,
            )
            return MemoryAddResponse(
                success=True,
                memory_id=result.id,
                message="Memory added to tiered storage",
            )

        # Flat MemoryService - add via add_messages
        if hasattr(memory, "add_messages"):
            from langchain_core.messages import HumanMessage

            await memory.add_messages(
                [HumanMessage(content=request.content)],
                metadata=request.metadata,
            )
            return MemoryAddResponse(
                success=True,
                message="Memory added to flat storage",
            )

        return MemoryAddResponse(
            success=False,
            message="No compatible memory storage method found",
        )
    except Exception as e:
        logger.error("memory.add_failed", error=str(e))
        return MemoryAddResponse(
            success=False,
            message=f"Failed to add memory: {str(e)}",
        )


@router.post("/search", response_model=MemorySearchResponse)
async def search_memory(request: MemorySearchRequest):
    """Search memories.

    Args:
        request: Search parameters.

    Returns:
        Search results ranked by relevance.
    """
    memory = get_active_memory()

    if memory is None:
        return MemorySearchResponse(results=[], total=0)

    try:
        results = []

        # TieredMemoryManager
        if hasattr(memory, "search_all_tiers"):
            search_results = await memory.search_all_tiers(
                query=request.query,
                limit=request.limit,
            )
            for r in search_results:
                results.append(
                    MemorySearchResult(
                        content=r.memory.content[:500],
                        category=r.memory.category.value
                        if hasattr(r.memory.category, "value")
                        else str(r.memory.category),
                        relevance_score=r.relevance_score,
                        created_at=str(r.memory.created_at),
                    )
                )

        # Flat MemoryService
        elif hasattr(memory, "search_relevant_memories"):
            raw_results = await memory.search_relevant_memories(
                query=request.query,
                limit=request.limit,
            )
            for r in raw_results:
                results.append(
                    MemorySearchResult(
                        content=str(r.get("memory", ""))[:500],
                        category=r.get("category", ""),
                        relevance_score=r.get("score", 0.0),
                        created_at=r.get("created_at", ""),
                    )
                )

        return MemorySearchResponse(results=results, total=len(results))
    except Exception as e:
        logger.error("memory.search_failed", error=str(e))
        return MemorySearchResponse(results=[], total=0)


@router.post("/context", response_model=MemoryContextResponse)
async def get_memory_context(request: MemoryContextRequest):
    """Get formatted memory context for prompt injection.

    Args:
        request: Context request parameters.

    Returns:
        Formatted memory context string.
    """
    memory = get_active_memory()

    if memory is None:
        return MemoryContextResponse(context="")

    try:
        # TieredMemoryManager
        if hasattr(memory, "get_memory_context"):
            context = memory.get_memory_context(
                query=request.query,
                max_length=request.max_length,
            )
            return MemoryContextResponse(context=context)

        # Flat MemoryService
        if hasattr(memory, "get_memory_context"):
            context = await memory.get_memory_context(query=request.query)
            return MemoryContextResponse(context=context)

        return MemoryContextResponse(context="")
    except Exception as e:
        logger.error("memory.context_failed", error=str(e))
        return MemoryContextResponse(context="")
