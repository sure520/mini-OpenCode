"""Tests for pre-compression archive mechanism.

Covers:
1. HistoryManager.archive_messages / load_archive
2. SessionManager.archive_before_compression
3. SessionManager.load_messages priority (archive > checkpointer > JSON)
4. MemoryMiddleware integration with archive hook
5. End-to-end: compress -> archive -> restore
"""

import asyncio
import json
import tempfile
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage

from mini_opencode.services.history_manager import HistoryManager
from mini_opencode.services.session_manager import SessionManager


# ==================== Fixtures ====================


@pytest.fixture
def temp_dir() -> Path:
    """Create a temporary directory for test storage."""
    with tempfile.TemporaryDirectory() as tmpdir:
        yield Path(tmpdir)


@pytest.fixture
def history_manager(temp_dir: Path) -> HistoryManager:
    """Create a HistoryManager with a temp directory."""
    return HistoryManager(temp_dir / "history")


@pytest.fixture
def sample_messages() -> list:
    """Create a sample message list for testing."""
    return [
        SystemMessage(content="You are a helpful assistant."),
        HumanMessage(content="Hello, help me with coding."),
        AIMessage(content="Sure! What do you need help with?"),
        HumanMessage(content="Fix my Python script."),
        AIMessage(
            content="Let me look at your script.",
            tool_calls=[{"id": "tc1", "name": "read", "args": {"path": "/tmp/script.py"}}],
        ),
        ToolMessage(content="print('hello world')", tool_call_id="tc1", name="read"),
        AIMessage(content="I see the issue. Your script needs..."),
    ]


@pytest.fixture
def session_manager(temp_dir: Path) -> SessionManager:
    """Create a SessionManager with a temp project directory."""
    return SessionManager(temp_dir / "project")


# ==================== HistoryManager Archive Tests ====================


class TestHistoryManagerArchive:
    """Tests for HistoryManager.archive_messages and load_archive."""

    def test_archive_creates_file(
        self, history_manager: HistoryManager, sample_messages: list
    ) -> None:
        """archive_messages creates an archive JSON file."""
        path = history_manager.archive_messages(sample_messages, "test_session_001")
        assert Path(path).exists()
        assert "test_session_001.json" in path

    def test_archive_content_roundtrip(
        self, history_manager: HistoryManager, sample_messages: list
    ) -> None:
        """Archived messages can be loaded back with correct content."""
        history_manager.archive_messages(sample_messages, "test_session_001")
        loaded = history_manager.load_archive("test_session_001")

        assert len(loaded) == len(sample_messages)
        assert isinstance(loaded[0], SystemMessage)
        assert loaded[0].content == "You are a helpful assistant."
        assert isinstance(loaded[1], HumanMessage)
        assert loaded[1].content == "Hello, help me with coding."

    def test_archive_nonexistent_returns_empty(
        self, history_manager: HistoryManager
    ) -> None:
        """load_archive returns empty list when no archive exists."""
        result = history_manager.load_archive("nonexistent_session")
        assert result == []

    def test_archive_cumulative_rounds(
        self, history_manager: HistoryManager, sample_messages: list
    ) -> None:
        """Multiple archive calls create cumulative rounds."""
        # First round: archive 7 messages
        history_manager.archive_messages(sample_messages, "test_session_001")

        # Second round: archive more messages (simulating after compression + new turns)
        new_messages = sample_messages + [
            HumanMessage(content="Thanks! Now help me with tests."),
            AIMessage(content="Sure, let's write tests."),
        ]
        history_manager.archive_messages(new_messages, "test_session_001")

        # Verify the archive file has 2 rounds
        archive_file = history_manager._archive_dir / "test_session_001.json"
        with open(archive_file, "r", encoding="utf-8") as f:
            data = json.load(f)

        assert data["compression_rounds"] == 2
        assert len(data["rounds"]) == 2
        assert data["rounds"][0]["message_count"] == 7
        assert data["rounds"][1]["message_count"] == 9

    def test_load_archive_returns_latest_round(
        self, history_manager: HistoryManager, sample_messages: list
    ) -> None:
        """load_archive returns the latest (most complete) round."""
        # Round 1: 7 messages
        history_manager.archive_messages(sample_messages, "test_session_001")

        # Round 2: 9 messages (more complete)
        extended = sample_messages + [
            HumanMessage(content="One more question."),
            AIMessage(content="Go ahead!"),
        ]
        history_manager.archive_messages(extended, "test_session_001")

        loaded = history_manager.load_archive("test_session_001")
        # Latest round has 9 messages
        assert len(loaded) == 9

    def test_archive_with_project_root(
        self, history_manager: HistoryManager, sample_messages: list, temp_dir: Path
    ) -> None:
        """archive_messages stores project_root metadata."""
        history_manager.archive_messages(
            sample_messages, "test_session_001", project_root=temp_dir
        )

        archive_file = history_manager._archive_dir / "test_session_001.json"
        with open(archive_file, "r", encoding="utf-8") as f:
            data = json.load(f)

        assert data["project_root"] == str(temp_dir)

    def test_archive_empty_messages(
        self, history_manager: HistoryManager
    ) -> None:
        """archive_messages handles empty message list."""
        path = history_manager.archive_messages([], "empty_session")
        assert Path(path).exists()

        loaded = history_manager.load_archive("empty_session")
        assert loaded == []

    def test_archive_separate_from_regular_history(
        self, history_manager: HistoryManager, sample_messages: list
    ) -> None:
        """Archive files are in archive/ subdirectory, not mixed with regular history."""
        # Save regular session
        history_manager.save_session(sample_messages, "session_001")

        # Archive pre-compression
        history_manager.archive_messages(sample_messages, "session_001")

        # Regular history is in history_dir
        regular_file = history_manager.history_dir / "session_001.json"
        assert regular_file.exists()

        # Archive is in archive subdirectory
        archive_file = history_manager._archive_dir / "session_001.json"
        assert archive_file.exists()

        # load_session reads regular history
        regular = history_manager.load_session("session_001")
        assert len(regular) == len(sample_messages)

        # load_archive reads archive
        archived = history_manager.load_archive("session_001")
        assert len(archived) == len(sample_messages)

    def test_archive_handles_corrupted_json(
        self, history_manager: HistoryManager, sample_messages: list
    ) -> None:
        """load_archive gracefully handles corrupted JSON files."""
        # Write corrupted JSON
        archive_file = history_manager._archive_dir / "corrupt_session.json"
        archive_file.write_text("{invalid json}}}", encoding="utf-8")

        result = history_manager.load_archive("corrupt_session")
        assert result == []


# ==================== SessionManager Archive Tests ====================


class TestSessionManagerArchive:
    """Tests for SessionManager.archive_before_compression and load_messages priority."""

    @pytest.mark.asyncio
    async def test_archive_before_compression(
        self, session_manager: SessionManager, sample_messages: list
    ) -> None:
        """archive_before_compression saves messages to archive."""
        # Set up session
        session_manager._session = session_manager._session.__class__(
            id="test_001", project_root=str(session_manager._project_root)
        )

        await session_manager.archive_before_compression(sample_messages)

        # Verify archive was created
        loaded = session_manager._history.load_archive("test_001")
        assert len(loaded) == len(sample_messages)

    @pytest.mark.asyncio
    async def test_archive_before_compression_empty(
        self, session_manager: SessionManager
    ) -> None:
        """archive_before_compression is a no-op for empty messages."""
        session_manager._session = session_manager._session.__class__(
            id="test_001", project_root=str(session_manager._project_root)
        )

        await session_manager.archive_before_compression([])

        # No archive should be created
        loaded = session_manager._history.load_archive("test_001")
        assert loaded == []

    @pytest.mark.asyncio
    async def test_load_messages_archive_priority(
        self, session_manager: SessionManager, sample_messages: list
    ) -> None:
        """load_messages prioritizes archive over checkpointer."""
        session_manager._session = session_manager._session.__class__(
            id="test_001", project_root=str(session_manager._project_root)
        )

        # Archive full messages
        await session_manager.archive_before_compression(sample_messages)

        # Mock agent with compressed (shorter) messages in checkpointer
        compressed_messages = [
            SystemMessage(content="[Summary of previous conversation]"),
            HumanMessage(content="Fix my Python script."),
            AIMessage(content="I see the issue."),
        ]
        mock_agent = MagicMock()
        mock_state = MagicMock()
        mock_state.values = {"messages": compressed_messages}
        mock_agent.aget_state = AsyncMock(return_value=mock_state)

        # load_messages should return the archived (full) messages
        result = await session_manager.load_messages(mock_agent)
        assert len(result) == len(sample_messages)  # full, not compressed

    @pytest.mark.asyncio
    async def test_load_messages_fallback_to_checkpointer(
        self, session_manager: SessionManager
    ) -> None:
        """load_messages falls back to checkpointer when no archive exists."""
        session_manager._session = session_manager._session.__class__(
            id="test_no_archive", project_root=str(session_manager._project_root)
        )

        # Mock agent with messages in checkpointer
        checkpoint_messages = [
            HumanMessage(content="Hello"),
            AIMessage(content="Hi there!"),
        ]
        mock_agent = MagicMock()
        mock_state = MagicMock()
        mock_state.values = {"messages": checkpoint_messages}
        mock_agent.aget_state = AsyncMock(return_value=mock_state)

        result = await session_manager.load_messages(mock_agent)
        assert len(result) == 2

    @pytest.mark.asyncio
    async def test_load_messages_fallback_chain(
        self, session_manager: SessionManager, sample_messages: list
    ) -> None:
        """load_messages follows priority: archive > checkpointer > JSON history."""
        session_manager._session = session_manager._session.__class__(
            id="test_chain", project_root=str(session_manager._project_root)
        )

        # No archive exists
        # Mock agent with no checkpointer state
        mock_agent = MagicMock()
        mock_agent.aget_state = AsyncMock(return_value=None)

        # Save to JSON history
        session_manager._history.save_session(
            sample_messages, "test_chain", project_root=str(session_manager._project_root)
        )

        # Should fall back to JSON history
        result = await session_manager.load_messages(mock_agent)
        assert len(result) == len(sample_messages)


# ==================== MemoryMiddleware Integration Tests ====================


class TestMemoryMiddlewareArchiveIntegration:
    """Tests for MemoryMiddleware archive integration."""

    @pytest.mark.asyncio
    async def test_archive_called_before_compression(self) -> None:
        """MemoryMiddleware calls archive_before_compression when compressing."""
        from mini_opencode.agents.middleware.memory_middleware import MemoryMiddleware

        # Set up mocks
        mock_memory_manager = MagicMock()
        mock_memory_manager.on_turn_start = AsyncMock()
        mock_memory_manager.on_pre_compress = AsyncMock()
        mock_memory_manager.prefetch_all = AsyncMock(return_value={})

        mock_compressor = MagicMock()
        mock_compressor._estimate_messages_tokens = MagicMock(return_value=50000)
        mock_compressor.should_compress = MagicMock(return_value=True)
        mock_compressor.compress = AsyncMock(return_value=[
            SystemMessage(content="[Compressed summary]"),
            AIMessage(content="Latest response"),
        ])

        mock_session_manager = MagicMock()
        mock_session_manager.archive_before_compression = AsyncMock()

        middleware = MemoryMiddleware(
            memory_manager=mock_memory_manager,
            compressor=mock_compressor,
            session_manager=mock_session_manager,
        )

        # Simulate abefore_agent
        messages = [
            HumanMessage(content="Hello"),
            AIMessage(content="Hi!"),
            HumanMessage(content="Help me code"),
        ]
        state = {"messages": messages}

        result = await middleware.abefore_agent(state, runtime=None)

        # Verify archive was called
        mock_session_manager.archive_before_compression.assert_called_once_with(messages)

        # Verify compression still happened
        mock_compressor.compress.assert_called_once_with(messages)
        assert result is not None
        assert "messages" in result

    @pytest.mark.asyncio
    async def test_no_archive_when_no_compression(self) -> None:
        """MemoryMiddleware does NOT call archive when compression is not needed."""
        from mini_opencode.agents.middleware.memory_middleware import MemoryMiddleware

        mock_memory_manager = MagicMock()
        mock_memory_manager.on_turn_start = AsyncMock()
        mock_memory_manager.prefetch_all = AsyncMock(return_value={})

        mock_compressor = MagicMock()
        mock_compressor._estimate_messages_tokens = MagicMock(return_value=1000)
        mock_compressor.should_compress = MagicMock(return_value=False)

        mock_session_manager = MagicMock()
        mock_session_manager.archive_before_compression = AsyncMock()

        middleware = MemoryMiddleware(
            memory_manager=mock_memory_manager,
            compressor=mock_compressor,
            session_manager=mock_session_manager,
        )

        state = {"messages": [HumanMessage(content="Hello")]}
        result = await middleware.abefore_agent(state, runtime=None)

        # Archive should NOT be called
        mock_session_manager.archive_before_compression.assert_not_called()

    @pytest.mark.asyncio
    async def test_no_archive_when_session_manager_none(self) -> None:
        """MemoryMiddleware works without session_manager (graceful degradation)."""
        from mini_opencode.agents.middleware.memory_middleware import MemoryMiddleware

        mock_memory_manager = MagicMock()
        mock_memory_manager.on_turn_start = AsyncMock()
        mock_memory_manager.on_pre_compress = AsyncMock()
        mock_memory_manager.prefetch_all = AsyncMock(return_value={})

        mock_compressor = MagicMock()
        mock_compressor._estimate_messages_tokens = MagicMock(return_value=50000)
        mock_compressor.should_compress = MagicMock(return_value=True)
        mock_compressor.compress = AsyncMock(return_value=[
            SystemMessage(content="[Compressed]"),
        ])

        middleware = MemoryMiddleware(
            memory_manager=mock_memory_manager,
            compressor=mock_compressor,
            session_manager=None,  # No session manager
        )

        state = {"messages": [HumanMessage(content="Hello"), AIMessage(content="Hi")]}
        result = await middleware.abefore_agent(state, runtime=None)

        # Should still compress without error
        mock_compressor.compress.assert_called_once()
        assert result is not None


# ==================== End-to-End Test ====================


class TestCompressionArchiveE2E:
    """End-to-end tests for the compress -> archive -> restore flow."""

    @pytest.mark.asyncio
    async def test_full_archive_restore_cycle(
        self, temp_dir: Path, sample_messages: list
    ) -> None:
        """Full cycle: archive → compress → restore shows complete messages."""
        project_root = temp_dir / "project"
        project_root.mkdir(parents=True, exist_ok=True)

        session_mgr = SessionManager(project_root)
        session_mgr._session = session_mgr._session.__class__(
            id="e2e_session", project_root=str(project_root)
        )

        # Step 1: Archive full messages before compression
        await session_mgr.archive_before_compression(sample_messages)

        # Step 2: Simulate compression (checkpoint now has compressed messages)
        compressed = [
            SystemMessage(content="[Summary: User asked for coding help]"),
            HumanMessage(content="Fix my Python script."),
            AIMessage(content="I see the issue."),
        ]
        mock_agent = MagicMock()
        mock_state = MagicMock()
        mock_state.values = {"messages": compressed}
        mock_agent.aget_state = AsyncMock(return_value=mock_state)

        # Step 3: Restore — should get the FULL archived messages
        restored = await session_mgr.load_messages(mock_agent)

        # Verify: restored messages are the FULL original, not compressed
        assert len(restored) == len(sample_messages)
        assert isinstance(restored[0], SystemMessage)
        assert restored[0].content == "You are a helpful assistant."
        assert isinstance(restored[1], HumanMessage)
        assert restored[1].content == "Hello, help me with coding."

    @pytest.mark.asyncio
    async def test_multiple_compression_rounds_preserved(
        self, temp_dir: Path
    ) -> None:
        """Multiple compression rounds are preserved in the archive."""
        project_root = temp_dir / "project"
        project_root.mkdir(parents=True, exist_ok=True)

        session_mgr = SessionManager(project_root)
        session_mgr._session = session_mgr._session.__class__(
            id="multi_compress", project_root=str(project_root)
        )

        # Round 1: 5 messages, then compress
        round1 = [
            HumanMessage(content="Question 1"),
            AIMessage(content="Answer 1"),
            HumanMessage(content="Question 2"),
            AIMessage(content="Answer 2"),
            HumanMessage(content="Question 3"),
        ]
        await session_mgr.archive_before_compression(round1)

        # Round 2: after compression + new messages, 8 messages total
        round2 = [
            SystemMessage(content="[Summary of Q1-A2]"),
            HumanMessage(content="Question 3"),
            AIMessage(content="Answer 3"),
            HumanMessage(content="Question 4"),
            AIMessage(content="Answer 4"),
            HumanMessage(content="Question 5"),
            AIMessage(content="Answer 5"),
            HumanMessage(content="Question 6"),
        ]
        await session_mgr.archive_before_compression(round2)

        # Restore should return the latest (most complete) round
        mock_agent = MagicMock()
        mock_agent.aget_state = AsyncMock(return_value=None)

        restored = await session_mgr.load_messages(mock_agent)
        assert len(restored) == 8  # latest round has 8 messages
