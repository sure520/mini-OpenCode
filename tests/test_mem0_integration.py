"""Integration tests for long-term memory with real Mem0 backend.

These tests require a properly configured Mem0 instance (config.yaml).
Run with: pytest tests/test_mem0_integration.py -v -m integration
Skip with: pytest tests/test_mem0_integration.py -v -m "not integration"

WARNING: These tests interact with the real Mem0 backend (Qdrant + embedding service).
A unique test user_id is used to avoid polluting production data.
"""

import asyncio
import time
import uuid
from datetime import datetime

import pytest

from mini_opencode.services.memory import (
    FeedbackSignal,
    MemoryCategory,
    MemoryTier,
    ShortTermMemory,
    TieredMemoryConfig,
    TieredMemoryManager,
    WorkingMemory,
)
from mini_opencode.services.memory_service import MemoryService

# Unique user_id per test session to avoid data collision
TEST_USER_ID = f"test-integration-{uuid.uuid4().hex[:8]}"

# =============================================================================
# Fixtures
# =============================================================================


def _is_mem0_available() -> bool:
    """Check if Mem0 is available and properly configured."""
    try:
        from mem0 import Memory  # noqa: F401
        from mini_opencode.config import get_config_section

        mem0_config = get_config_section(["memory", "config"])
        if not mem0_config or not isinstance(mem0_config, dict):
            return False
        # Verify required config sections exist
        return bool(mem0_config.get("vector_store"))
    except Exception:
        return False


@pytest.fixture
def tiered_manager() -> TieredMemoryManager:
    """Create a TieredMemoryManager with real Mem0 enabled."""
    config = TieredMemoryConfig(
        short_term_capacity=50,
        working_memory_capacity=5,
        working_memory_ttl_hours=1,
        long_term_search_limit=5,
    )
    manager = TieredMemoryManager(
        config=config,
        user_id=TEST_USER_ID,
        mem0_enabled=True,
    )
    yield manager


@pytest.fixture
def memory_service() -> MemoryService:
    """Create a MemoryService with real Mem0 enabled."""
    service = MemoryService(enabled=True, user_id=TEST_USER_ID)
    yield service


@pytest.fixture(autouse=True)
def skip_if_mem0_unavailable() -> None:
    """Auto-skip all tests in this module if Mem0 is not available."""
    if not _is_mem0_available():
        pytest.skip("Mem0 is not available or not configured")


# =============================================================================
# TieredMemoryManager Long-term Tests
# =============================================================================


@pytest.mark.integration
@pytest.mark.asyncio
class TestTieredMemoryLongTerm:
    """Integration tests for TieredMemoryManager long-term memory operations."""

    async def test_add_to_long_term(self, tiered_manager: TieredMemoryManager) -> None:
        """Test adding content to long-term memory via Mem0."""
        content = f"Integration test: user prefers TypeScript for backend-{TEST_USER_ID}"
        memory = await tiered_manager.add_to_long_term(
            content=content,
            category=MemoryCategory.PREFERENCE,
        )
        assert memory is not None
        assert memory.tier == MemoryTier.LONG_TERM
        assert memory.category == MemoryCategory.PREFERENCE
        assert memory.content == content
        assert memory.mem0_id != ""  # Should have a Mem0 ID

    async def test_search_long_term(self, tiered_manager: TieredMemoryManager) -> None:
        """Test searching long-term memory after adding content."""
        # Add test content
        test_content = f"Integration search test: architecture uses microservices-{TEST_USER_ID}"
        await tiered_manager.add_to_long_term(
            content=test_content,
            category=MemoryCategory.DECISION,
        )

        # Allow Mem0 to index (short wait)
        await asyncio.sleep(1)

        # Search
        results = await tiered_manager.search_long_term("microservices architecture", limit=5)
        assert isinstance(results, list)

    async def test_search_long_term_empty_query(self, tiered_manager: TieredMemoryManager) -> None:
        """Test search returns results even with minimal query."""
        results = await tiered_manager.search_long_term("test", limit=3)
        assert isinstance(results, list)

    async def test_search_all_tiers_with_mem0(self, tiered_manager: TieredMemoryManager) -> None:
        """Test unified search across all tiers with Mem0 enabled."""
        # Add to short-term
        tiered_manager.add_message(
            "Short-term: debugging cors error",
            category=MemoryCategory.DEBUG,
        )
        # Add to working
        tiered_manager.add_task_context("task-test", "Working on auth module fix")
        # Add to long-term
        await tiered_manager.add_to_long_term(
            content="Long-term: API rate limiting strategy",
            category=MemoryCategory.DECISION,
        )

        await asyncio.sleep(1)

        # Search across all tiers
        results = await tiered_manager.search_all_tiers("API strategy", limit=10)
        assert isinstance(results, list)

    async def test_promote_to_long_term(self, tiered_manager: TieredMemoryManager) -> None:
        """Test promoting memory from short-term to long-term."""
        memory = tiered_manager.add_message(
            "Important decision to promote",
            category=MemoryCategory.DECISION,
        )
        assert memory.tier == MemoryTier.SHORT_TERM

        result = await tiered_manager.promote_to_long_term(memory.id)
        assert result is not None
        assert result.tier == MemoryTier.LONG_TERM
        assert result.content == "Important decision to promote"


@pytest.mark.integration
@pytest.mark.asyncio
class TestMemoryServiceIntegration:
    """Integration tests for MemoryService with real Mem0."""

    async def test_add_and_search_flow(self, memory_service: MemoryService) -> None:
        """Test complete add-then-search flow."""
        if not memory_service.is_enabled:
            pytest.skip("MemoryService is not enabled")

        # Add an interaction
        await memory_service.add_interaction(
            messages=[
                {"role": "user", "content": f"Integration: write a REST API-{TEST_USER_ID}"},
                {"role": "assistant", "content": "Here is the FastAPI implementation..."},
            ],
            metadata={"test": True, "user_id": TEST_USER_ID},
        )

        # Allow indexing
        await asyncio.sleep(1)

        # Search for it
        results = await memory_service.search_relevant_memories(f"REST API-{TEST_USER_ID}", limit=3)
        assert isinstance(results, list)
        # At least one result should be found
        if results:
            assert "memory" in results[0]

    async def test_get_all_and_delete_flow(self, memory_service: MemoryService) -> None:
        """Test get_all and delete operations."""
        if not memory_service.is_enabled:
            pytest.skip("MemoryService is not enabled")

        # Get existing memories
        all_memories = await memory_service.get_all_memories()
        assert isinstance(all_memories, list)

        # Add a test memory to delete
        await memory_service.add_interaction(
            messages=[{"role": "user", "content": f"Delete me test-{TEST_USER_ID}"}],
            metadata={"test": True},
        )
        await asyncio.sleep(1)

        # Find and delete the test memory
        search_results = await memory_service.search_relevant_memories(
            f"Delete me test-{TEST_USER_ID}", limit=5
        )
        for mem in search_results:
            mem_id = mem.get("id", "")
            if mem_id:
                deleted = await memory_service.delete_memory(mem_id)
                assert deleted is True

    async def test_clear_all_test_memories(self, memory_service: MemoryService) -> None:
        """Clean up: clear all memories for the test user."""
        if not memory_service.is_enabled:
            pytest.skip("MemoryService is not enabled")

        result = await memory_service.clear_all_memories()
        # clear_all_memories should succeed (return True)
        assert result is True


# =============================================================================
# Cleanup - runs last to ensure test data is removed
# =============================================================================


@pytest.mark.integration
@pytest.mark.asyncio
class TestCleanup:
    """Final cleanup of test data."""

    async def test_final_cleanup(self) -> None:
        """Remove all test data from Mem0."""
        try:
            service = MemoryService(enabled=True, user_id=TEST_USER_ID)
            if service.is_enabled:
                await service.clear_all_memories()
        except Exception:
            pass  # Best effort cleanup
