"""Unit tests for MemoryService class.

Tests cover:
- Initialization (enabled/disabled, with/without config)
- add_interaction / add_messages
- search_relevant_memories
- get_memory_context
- get_all_memories / delete_memory / clear_all_memories
- update_user_id
- Error handling and disabled state fallbacks
"""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from langchain_core.messages import AIMessage, HumanMessage

from mini_opencode.services.memory_service import MemoryService


# =============================================================================
# Fixtures
# =============================================================================


@pytest.fixture
def mock_mem0_client() -> MagicMock:
    """Create a mock Mem0 Memory client."""
    mock = MagicMock()
    mock.add = MagicMock(return_value={"results": [{"id": "mem-001"}]})
    mock.search = MagicMock(return_value={
        "results": [
            {"id": "r1", "memory": "Test memory 1", "score": 0.9},
            {"id": "r2", "memory": "Test memory 2", "score": 0.7},
        ]
    })
    mock.get_all = MagicMock(return_value={
        "results": [
            {"id": "r1", "memory": "Memory one"},
            {"id": "r2", "memory": "Memory two"},
        ]
    })
    mock.delete = MagicMock(return_value=True)
    mock.delete_all = MagicMock(return_value=True)
    return mock


@pytest.fixture
def enabled_service(mock_mem0_client: MagicMock) -> MemoryService:
    """Create a MemoryService with mocked Mem0 enabled."""
    with patch("mem0.Memory", return_value=mock_mem0_client):
        with patch("mini_opencode.services.memory_service.get_config_section", return_value={}):
            service = MemoryService(enabled=True, user_id="test-user")
            service._memory = mock_mem0_client
            return service


@pytest.fixture
def disabled_service() -> MemoryService:
    """Create a MemoryService with memory disabled."""
    return MemoryService(enabled=False, user_id="test-user")


# =============================================================================
# Initialization Tests
# =============================================================================


class TestMemoryServiceInit:
    """Tests for MemoryService initialization."""

    def test_init_enabled_with_config(self, mock_mem0_client: MagicMock) -> None:
        """Test initialization with memory enabled and config."""
        with patch("mem0.Memory", return_value=mock_mem0_client):
            with patch(
                "mini_opencode.services.memory_service.get_config_section",
                return_value={"vector_store": {"provider": "qdrant"}},
            ):
                service = MemoryService(enabled=True, user_id="user-1")
                assert service._enabled is True
                assert service._user_id == "user-1"

    def test_init_disabled(self) -> None:
        """Test initialization with memory disabled."""
        service = MemoryService(enabled=False, user_id="user-2")
        assert service._enabled is False
        assert service._user_id == "user-2"
        assert service.is_enabled is False

    def test_init_import_error_graceful(self) -> None:
        """Test graceful handling when mem0 is not installed."""
        with patch.dict("sys.modules", {"mem0": None}):
            service = MemoryService(enabled=True, user_id="test")
            assert service.is_enabled is False

    def test_init_init_error_graceful(self) -> None:
        """Test graceful handling when mem0 init raises exception."""
        mock_mem = MagicMock()
        mock_mem.from_config.side_effect = RuntimeError("Init failed")
        with patch("mem0.Memory", mock_mem):
            service = MemoryService(enabled=True, user_id="test")
            assert service.is_enabled is False

    def test_is_enabled_false_when_memory_none(self) -> None:
        """Test is_enabled returns False when _memory is None."""
        with patch("mem0.Memory", return_value=MagicMock()):
            service = MemoryService(enabled=True, user_id="test")
            service._memory = None
            assert service.is_enabled is False


# =============================================================================
# add_interaction Tests
# =============================================================================


class TestAddInteraction:
    """Tests for MemoryService.add_interaction."""

    async def test_add_success(self, enabled_service: MemoryService, mock_mem0_client: MagicMock) -> None:
        """Test successful interaction addition."""
        result = await enabled_service.add_interaction(
            messages=[{"role": "user", "content": "Hello"}],
            metadata={"source": "test"},
        )
        assert result is not None
        mock_mem0_client.add.assert_called_once()

    async def test_add_disabled(self, disabled_service: MemoryService) -> None:
        """Test add returns None when service is disabled."""
        result = await disabled_service.add_interaction(
            messages=[{"role": "user", "content": "Hello"}],
        )
        assert result is None

    async def test_add_when_not_enabled(self, enabled_service: MemoryService) -> None:
        """Test add returns None when _memory is None."""
        enabled_service._memory = None
        result = await enabled_service.add_interaction(
            messages=[{"role": "user", "content": "Hello"}],
        )
        assert result is None

    async def test_add_error_returns_none(self, enabled_service: MemoryService, mock_mem0_client: MagicMock) -> None:
        """Test add returns None on Mem0 error."""
        mock_mem0_client.add.side_effect = RuntimeError("Mem0 error")
        result = await enabled_service.add_interaction(
            messages=[{"role": "user", "content": "Hello"}],
        )
        assert result is None


# =============================================================================
# add_messages Tests
# =============================================================================


class TestAddMessages:
    """Tests for MemoryService.add_messages."""

    async def test_add_human_ai_messages(self, enabled_service: MemoryService, mock_mem0_client: MagicMock) -> None:
        """Test adding LangChain HumanMessage and AIMessage."""
        messages = [
            HumanMessage(content="User query"),
            AIMessage(content="AI response"),
        ]
        result = await enabled_service.add_messages(messages, metadata={"key": "val"})
        assert result is not None
        mock_mem0_client.add.assert_called_once()

    async def test_add_messages_disabled(self, disabled_service: MemoryService) -> None:
        """Test add_messages returns None when disabled."""
        result = await disabled_service.add_messages([HumanMessage(content="Hi")])
        assert result is None

    async def test_add_empty_messages(self, enabled_service: MemoryService) -> None:
        """Test add_messages with empty list returns None."""
        result = await enabled_service.add_messages([])
        assert result is None


# =============================================================================
# search_relevant_memories Tests
# =============================================================================


class TestSearchMemories:
    """Tests for MemoryService.search_relevant_memories."""

    async def test_search_success(self, enabled_service: MemoryService, mock_mem0_client: MagicMock) -> None:
        """Test successful memory search."""
        results = await enabled_service.search_relevant_memories("test query")
        assert len(results) == 2
        assert results[0]["memory"] == "Test memory 1"
        mock_mem0_client.search.assert_called_once_with(
            query="test query",
            user_id="test-user",
            limit=5,
        )

    async def test_search_with_limit(self, enabled_service: MemoryService, mock_mem0_client: MagicMock) -> None:
        """Test search with custom limit."""
        await enabled_service.search_relevant_memories("query", limit=3)
        mock_mem0_client.search.assert_called_with(
            query="query", user_id="test-user", limit=3
        )

    async def test_search_disabled(self, disabled_service: MemoryService) -> None:
        """Test search returns empty when disabled."""
        results = await disabled_service.search_relevant_memories("query")
        assert results == []

    async def test_search_error_returns_empty(self, enabled_service: MemoryService, mock_mem0_client: MagicMock) -> None:
        """Test search returns empty on error."""
        mock_mem0_client.search.side_effect = RuntimeError("Search failed")
        results = await enabled_service.search_relevant_memories("query")
        assert results == []

    async def test_search_non_dict_result(self, enabled_service: MemoryService, mock_mem0_client: MagicMock) -> None:
        """Test search when result is not a dict."""
        mock_mem0_client.search.return_value = "not a dict"
        results = await enabled_service.search_relevant_memories("query")
        assert results == []


# =============================================================================
# get_memory_context Tests
# =============================================================================


class TestMemoryContext:
    """Tests for MemoryService.get_memory_context."""

    async def test_context_success(self, enabled_service: MemoryService, mock_mem0_client: MagicMock) -> None:
        """Test getting formatted memory context."""
        with patch.object(
            enabled_service,
            "search_relevant_memories",
            AsyncMock(return_value=[
                {"memory": "User prefers dark theme"},
                {"memory": "Project uses React"},
            ]),
        ):
            context = await enabled_service.get_memory_context("theme", limit=2)
            assert "Relevant Context from Past Interactions" in context
            assert "User prefers dark theme" in context
            assert "Project uses React" in context

    async def test_context_disabled(self, disabled_service: MemoryService) -> None:
        """Test context returns empty string when disabled."""
        context = await disabled_service.get_memory_context("query")
        assert context == ""

    async def test_context_empty_results(self, enabled_service: MemoryService) -> None:
        """Test context with empty search results."""
        with patch.object(enabled_service, "search_relevant_memories",
                          AsyncMock(return_value=[])):
            context = await enabled_service.get_memory_context("query")
            assert context == ""

    async def test_context_handles_empty_memory_field(self, enabled_service: MemoryService) -> None:
        """Test context filters out memories with empty 'memory' field."""
        with patch.object(
            enabled_service,
            "search_relevant_memories",
            AsyncMock(return_value=[
                {"memory": ""},
                {"memory": "Valid memory"},
            ]),
        ):
            context = await enabled_service.get_memory_context("query")
            assert "Valid memory" in context
            # The empty one should be filtered out


# =============================================================================
# get_all_memories Tests
# =============================================================================


class TestGetAllMemories:
    """Tests for MemoryService.get_all_memories."""

    async def test_get_all_success(self, enabled_service: MemoryService, mock_mem0_client: MagicMock) -> None:
        """Test getting all memories."""
        results = await enabled_service.get_all_memories()
        assert len(results) == 2
        mock_mem0_client.get_all.assert_called_once_with(user_id="test-user")

    async def test_get_all_disabled(self, disabled_service: MemoryService) -> None:
        """Test get_all returns empty when disabled."""
        results = await disabled_service.get_all_memories()
        assert results == []

    async def test_get_all_error_returns_empty(self, enabled_service: MemoryService, mock_mem0_client: MagicMock) -> None:
        """Test get_all returns empty on error."""
        mock_mem0_client.get_all.side_effect = RuntimeError("Get failed")
        results = await enabled_service.get_all_memories()
        assert results == []

    async def test_get_all_non_dict_result(self, enabled_service: MemoryService, mock_mem0_client: MagicMock) -> None:
        """Test get_all when result is not a dict."""
        mock_mem0_client.get_all.return_value = "not dict"
        results = await enabled_service.get_all_memories()
        assert results == []


# =============================================================================
# delete_memory Tests
# =============================================================================


class TestDeleteMemory:
    """Tests for MemoryService.delete_memory."""

    async def test_delete_success(self, enabled_service: MemoryService, mock_mem0_client: MagicMock) -> None:
        """Test successful memory deletion."""
        result = await enabled_service.delete_memory("mem-001")
        assert result is True
        mock_mem0_client.delete.assert_called_once_with(memory_id="mem-001")

    async def test_delete_disabled(self, disabled_service: MemoryService) -> None:
        """Test delete returns False when disabled."""
        result = await disabled_service.delete_memory("mem-001")
        assert result is False

    async def test_delete_error_returns_false(self, enabled_service: MemoryService, mock_mem0_client: MagicMock) -> None:
        """Test delete returns False on error."""
        mock_mem0_client.delete.side_effect = RuntimeError("Delete failed")
        result = await enabled_service.delete_memory("mem-001")
        assert result is False


# =============================================================================
# clear_all_memories Tests
# =============================================================================


class TestClearAllMemories:
    """Tests for MemoryService.clear_all_memories."""

    async def test_clear_all_success(self, enabled_service: MemoryService, mock_mem0_client: MagicMock) -> None:
        """Test successful clear all."""
        result = await enabled_service.clear_all_memories()
        assert result is True
        mock_mem0_client.delete_all.assert_called_once_with(user_id="test-user")

    async def test_clear_all_disabled(self, disabled_service: MemoryService) -> None:
        """Test clear_all returns False when disabled."""
        result = await disabled_service.clear_all_memories()
        assert result is False

    async def test_clear_all_error_returns_false(self, enabled_service: MemoryService, mock_mem0_client: MagicMock) -> None:
        """Test clear_all returns False on error."""
        mock_mem0_client.delete_all.side_effect = RuntimeError("Clear failed")
        result = await enabled_service.clear_all_memories()
        assert result is False


# =============================================================================
# update_user_id Tests
# =============================================================================


class TestUpdateUserId:
    """Tests for MemoryService.update_user_id."""

    def test_update_user_id(self, enabled_service: MemoryService) -> None:
        """Test updating user ID."""
        enabled_service.update_user_id("new-user")
        assert enabled_service._user_id == "new-user"
