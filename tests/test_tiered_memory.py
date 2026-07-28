"""Unit tests for the tiered memory system (P2.4).

Tests cover:
- Memory type definitions
- Time decay algorithms
- Importance scoring
- Short-term memory store
- Working memory store
- Tiered memory manager
"""

import math
from datetime import datetime, timedelta

import pytest

from mini_opencode.services.memory import (
    CATEGORY_IMPORTANCE_SCORES,
    ContentAnalyzer,
    DecayCalculator,
    FeedbackEvent,
    FeedbackSignal,
    ImportanceMetrics,
    ImportanceScorer,
    LongTermMemory,
    Memory,
    MemoryCategory,
    MemorySearchResult,
    MemoryTier,
    ShortTermMemory,
    ShortTermStore,
    TieredMemoryConfig,
    TieredMemoryManager,
    WorkingMemory,
    WorkingStore,
    calculate_access_boost,
    calculate_relevance_score,
    calculate_time_decay,
    get_decay_tier,
)


# =============================================================================
# Memory Types Tests
# =============================================================================


class TestMemoryTier:
    """Tests for MemoryTier enum."""

    def test_tier_values(self) -> None:
        """Test tier enum values."""
        assert MemoryTier.SHORT_TERM.value == "short_term"
        assert MemoryTier.WORKING.value == "working"
        assert MemoryTier.LONG_TERM.value == "long_term"


class TestMemoryCategory:
    """Tests for MemoryCategory enum."""

    def test_category_values(self) -> None:
        """Test category enum values."""
        assert MemoryCategory.DECISION.value == "decision"
        assert MemoryCategory.PREFERENCE.value == "preference"
        assert MemoryCategory.CODE.value == "code"
        assert MemoryCategory.TASK.value == "task"
        assert MemoryCategory.CONVERSATION.value == "conversation"
        assert MemoryCategory.DEBUG.value == "debug"

    def test_category_importance_scores(self) -> None:
        """Test default importance scores by category."""
        assert CATEGORY_IMPORTANCE_SCORES[MemoryCategory.DECISION] == 0.8
        assert CATEGORY_IMPORTANCE_SCORES[MemoryCategory.PREFERENCE] == 0.8
        assert CATEGORY_IMPORTANCE_SCORES[MemoryCategory.CODE] == 0.5
        assert CATEGORY_IMPORTANCE_SCORES[MemoryCategory.TASK] == 0.5
        assert CATEGORY_IMPORTANCE_SCORES[MemoryCategory.CONVERSATION] == 0.3
        assert CATEGORY_IMPORTANCE_SCORES[MemoryCategory.DEBUG] == 0.2


class TestMemory:
    """Tests for Memory dataclass."""

    def test_memory_creation(self) -> None:
        """Test creating a memory instance."""
        memory = Memory(
            id="test-id",
            content="Test content",
            tier=MemoryTier.SHORT_TERM,
        )
        assert memory.id == "test-id"
        assert memory.content == "Test content"
        assert memory.tier == MemoryTier.SHORT_TERM
        assert memory.category == MemoryCategory.CONVERSATION
        assert memory.importance_score == 0.3

    def test_memory_to_dict(self) -> None:
        """Test converting memory to dictionary."""
        memory = Memory(
            id="test-id",
            content="Test content",
            tier=MemoryTier.LONG_TERM,
            category=MemoryCategory.DECISION,
            importance_score=0.8,
        )
        data = memory.to_dict()
        assert data["id"] == "test-id"
        assert data["tier"] == "long_term"
        assert data["category"] == "decision"
        assert data["importance_score"] == 0.8

    def test_memory_from_dict(self) -> None:
        """Test creating memory from dictionary."""
        data = {
            "id": "test-id",
            "content": "Test content",
            "tier": "working",
            "category": "code",
            "created_at": datetime.now().isoformat(),
            "last_accessed": datetime.now().isoformat(),
            "access_count": 5,
            "importance_score": 0.6,
            "metadata": {"key": "value"},
        }
        memory = Memory.from_dict(data)
        assert memory.id == "test-id"
        assert memory.tier == MemoryTier.WORKING
        assert memory.category == MemoryCategory.CODE
        assert memory.access_count == 5

    def test_memory_update_access(self) -> None:
        """Test updating access time and count."""
        memory = Memory(
            id="test-id",
            content="Test",
            tier=MemoryTier.SHORT_TERM,
        )
        initial_count = memory.access_count
        memory.update_access()
        assert memory.access_count == initial_count + 1


class TestShortTermMemory:
    """Tests for ShortTermMemory dataclass."""

    def test_short_term_memory_tier(self) -> None:
        """Test short-term memory has correct tier."""
        memory = ShortTermMemory(
            id="test",
            content="Test",
            tier=MemoryTier.SHORT_TERM,  # Will be overridden
            session_id="session-1",
        )
        assert memory.tier == MemoryTier.SHORT_TERM
        assert memory.session_id == "session-1"


class TestWorkingMemory:
    """Tests for WorkingMemory dataclass."""

    def test_working_memory_expiration(self) -> None:
        """Test working memory expiration logic."""
        memory = WorkingMemory(
            id="test",
            content="Test",
            tier=MemoryTier.WORKING,
            task_id="task-1",
        )
        assert memory.tier == MemoryTier.WORKING
        assert memory.expires_at is not None
        assert not memory.is_expired()

    def test_working_memory_expired(self) -> None:
        """Test expired working memory detection."""
        memory = WorkingMemory(
            id="test",
            content="Test",
            tier=MemoryTier.WORKING,
            task_id="task-1",
            expires_at=datetime.now() - timedelta(hours=1),
        )
        assert memory.is_expired()


class TestLongTermMemory:
    """Tests for LongTermMemory dataclass."""

    def test_long_term_memory_fields(self) -> None:
        """Test long-term memory specific fields."""
        memory = LongTermMemory(
            id="test",
            content="Test",
            tier=MemoryTier.LONG_TERM,
            mem0_id="mem0-123",
            vector_id="vec-456",
            decay_factor=0.75,
        )
        assert memory.tier == MemoryTier.LONG_TERM
        assert memory.mem0_id == "mem0-123"
        assert memory.decay_factor == 0.75


class TestTieredMemoryConfig:
    """Tests for TieredMemoryConfig."""

    def test_default_config(self) -> None:
        """Test default configuration values."""
        config = TieredMemoryConfig()
        assert config.short_term_capacity == 100
        assert config.working_memory_capacity == 10
        assert config.working_memory_ttl_hours == 24
        assert config.decay_half_life_days == 30.0
        assert config.min_decay_factor == 0.1

    def test_config_from_dict(self) -> None:
        """Test creating config from dictionary."""
        data = {
            "short_term_capacity": 50,
            "decay_half_life_days": 14.0,
        }
        config = TieredMemoryConfig.from_dict(data)
        assert config.short_term_capacity == 50
        assert config.decay_half_life_days == 14.0


# =============================================================================
# Time Decay Tests
# =============================================================================


class TestCalculateTimeDecay:
    """Tests for calculate_time_decay function."""

    def test_no_decay_for_new_memory(self) -> None:
        """Test that new memories have no decay."""
        now = datetime.now()
        decay = calculate_time_decay(now, now)
        assert decay == 1.0

    def test_half_decay_at_half_life(self) -> None:
        """Test half decay at half-life point."""
        now = datetime.now()
        old = now - timedelta(days=30)
        decay = calculate_time_decay(old, now, half_life_days=30.0)
        assert 0.49 <= decay <= 0.51

    def test_quarter_decay_at_double_half_life(self) -> None:
        """Test quarter decay at double half-life."""
        now = datetime.now()
        old = now - timedelta(days=60)
        decay = calculate_time_decay(old, now, half_life_days=30.0)
        assert 0.24 <= decay <= 0.26

    def test_minimum_decay_enforced(self) -> None:
        """Test minimum decay factor is enforced."""
        now = datetime.now()
        very_old = now - timedelta(days=365)
        decay = calculate_time_decay(very_old, now, min_decay=0.1)
        assert decay >= 0.1

    def test_future_date_returns_one(self) -> None:
        """Test future dates return 1.0."""
        now = datetime.now()
        future = now + timedelta(days=10)
        decay = calculate_time_decay(future, now)
        assert decay == 1.0

    def test_zero_half_life_returns_one(self) -> None:
        """Test zero half-life returns 1.0."""
        now = datetime.now()
        old = now - timedelta(days=30)
        decay = calculate_time_decay(old, now, half_life_days=0.0)
        assert decay == 1.0


class TestCalculateAccessBoost:
    """Tests for calculate_access_boost function."""

    def test_no_boost_for_zero_access(self) -> None:
        """Test no boost for zero access count."""
        now = datetime.now()
        boost = calculate_access_boost(0, now, now)
        assert boost == 0.0

    def test_boost_for_single_access(self) -> None:
        """Test boost for single access."""
        now = datetime.now()
        boost = calculate_access_boost(1, now, now)
        assert boost > 0

    def test_boost_capped_at_maximum(self) -> None:
        """Test boost is capped at 0.5."""
        now = datetime.now()
        boost = calculate_access_boost(1000, now, now)
        assert boost <= 0.5


class TestCalculateRelevanceScore:
    """Tests for calculate_relevance_score function."""

    def test_high_relevance_score(self) -> None:
        """Test high relevance for good match."""
        score = calculate_relevance_score(
            similarity=0.9,
            decay_factor=1.0,
            importance=0.8,
        )
        # 0.5*0.9 + 0.2*1.0 + 0.3*0.8 = 0.45 + 0.2 + 0.24 = 0.89
        assert 0.88 <= score <= 0.90

    def test_low_relevance_score(self) -> None:
        """Test low relevance for poor match."""
        score = calculate_relevance_score(
            similarity=0.2,
            decay_factor=0.3,
            importance=0.2,
        )
        # 0.5*0.2 + 0.2*0.3 + 0.3*0.2 = 0.1 + 0.06 + 0.06 = 0.22
        assert 0.21 <= score <= 0.23

    def test_custom_weights(self) -> None:
        """Test with custom weights."""
        score = calculate_relevance_score(
            similarity=1.0,
            decay_factor=0.0,
            importance=0.0,
            weights={"similarity": 1.0, "decay": 0.0, "importance": 0.0},
        )
        assert score == 1.0


class TestGetDecayTier:
    """Tests for get_decay_tier function."""

    def test_fresh_tier(self) -> None:
        """Test fresh tier detection."""
        assert get_decay_tier(0.9) == "fresh"
        assert get_decay_tier(0.8) == "fresh"

    def test_recent_tier(self) -> None:
        """Test recent tier detection."""
        assert get_decay_tier(0.7) == "recent"
        assert get_decay_tier(0.5) == "recent"

    def test_aging_tier(self) -> None:
        """Test aging tier detection."""
        assert get_decay_tier(0.4) == "aging"
        assert get_decay_tier(0.25) == "aging"

    def test_old_tier(self) -> None:
        """Test old tier detection."""
        assert get_decay_tier(0.2) == "old"
        assert get_decay_tier(0.1) == "old"


class TestDecayCalculator:
    """Tests for DecayCalculator class."""

    def test_calculator_initialization(self) -> None:
        """Test calculator initialization."""
        calc = DecayCalculator(half_life_days=14.0, min_decay=0.05)
        assert calc.half_life_days == 14.0
        assert calc.min_decay == 0.05

    def test_calculator_full_relevance(self) -> None:
        """Test full relevance calculation."""
        calc = DecayCalculator()
        now = datetime.now()
        score = calc.calculate_full_relevance(
            similarity=0.8,
            created_at=now,
            importance=0.6,
        )
        assert score > 0


# =============================================================================
# Importance Scoring Tests
# =============================================================================


class TestFeedbackSignal:
    """Tests for FeedbackSignal enum."""

    def test_positive_signals(self) -> None:
        """Test positive feedback signals."""
        assert FeedbackSignal.THUMBS_UP.value == "thumbs_up"
        assert FeedbackSignal.COPY.value == "copy"

    def test_negative_signals(self) -> None:
        """Test negative feedback signals."""
        assert FeedbackSignal.THUMBS_DOWN.value == "thumbs_down"
        assert FeedbackSignal.DELETE.value == "delete"


class TestImportanceMetrics:
    """Tests for ImportanceMetrics dataclass."""

    def test_total_score_calculation(self) -> None:
        """Test total score calculation."""
        metrics = ImportanceMetrics(
            base_score=0.5,
            feedback_score=0.2,
            reference_count=0,
        )
        assert metrics.total_score == 0.7

    def test_total_score_clamped(self) -> None:
        """Test total score is clamped to [0, 1]."""
        metrics = ImportanceMetrics(
            base_score=0.9,
            feedback_score=0.5,
        )
        assert metrics.total_score == 1.0

        metrics_negative = ImportanceMetrics(
            base_score=0.2,
            feedback_score=-0.5,
        )
        assert metrics_negative.total_score >= 0.0


class TestImportanceScorer:
    """Tests for ImportanceScorer class."""

    def test_initial_score_by_category(self) -> None:
        """Test initial score based on category."""
        scorer = ImportanceScorer()
        assert scorer.calculate_initial_score("test", MemoryCategory.DECISION) == 0.8
        assert scorer.calculate_initial_score("test", MemoryCategory.CODE) == 0.5
        assert scorer.calculate_initial_score("test", MemoryCategory.CONVERSATION) == 0.3

    def test_category_auto_detection_decision(self) -> None:
        """Test auto-detection of decision category."""
        scorer = ImportanceScorer()
        content = "We decided to use React for the frontend"
        category = scorer._detect_category(content)
        assert category == MemoryCategory.DECISION

    def test_category_auto_detection_code(self) -> None:
        """Test auto-detection of code category."""
        scorer = ImportanceScorer()
        content = "```python\ndef hello():\n    pass\n```"
        category = scorer._detect_category(content)
        assert category == MemoryCategory.CODE

    def test_category_auto_detection_conversation(self) -> None:
        """Test auto-detection of conversation category."""
        scorer = ImportanceScorer()
        content = "Hello, how are you today?"
        category = scorer._detect_category(content)
        assert category == MemoryCategory.CONVERSATION

    def test_apply_positive_feedback(self) -> None:
        """Test applying positive feedback."""
        scorer = ImportanceScorer()
        metrics = ImportanceMetrics(base_score=0.5)
        scorer.apply_feedback(metrics, FeedbackSignal.THUMBS_UP)
        assert metrics.feedback_score > 0
        assert metrics.positive_signals == 1

    def test_apply_negative_feedback(self) -> None:
        """Test applying negative feedback."""
        scorer = ImportanceScorer()
        metrics = ImportanceMetrics(base_score=0.5)
        scorer.apply_feedback(metrics, FeedbackSignal.THUMBS_DOWN)
        assert metrics.feedback_score < 0
        assert metrics.negative_signals == 1

    def test_importance_level(self) -> None:
        """Test importance level descriptions."""
        scorer = ImportanceScorer()
        assert scorer.get_importance_level(0.9) == "critical"
        assert scorer.get_importance_level(0.7) == "high"
        assert scorer.get_importance_level(0.5) == "medium"
        assert scorer.get_importance_level(0.3) == "low"
        assert scorer.get_importance_level(0.1) == "minimal"


class TestContentAnalyzer:
    """Tests for ContentAnalyzer class."""

    def test_analyze_code_content(self) -> None:
        """Test analyzing code content."""
        analyzer = ContentAnalyzer()
        result = analyzer.analyze_content("```python\ndef test():\n    pass\n```")
        assert result["has_code"] is True

    def test_analyze_decision_content(self) -> None:
        """Test analyzing decision content."""
        analyzer = ContentAnalyzer()
        result = analyzer.analyze_content("We decided to use TypeScript for this project")
        assert result["has_decision"] is True

    def test_analyze_actionable_content(self) -> None:
        """Test analyzing actionable content."""
        analyzer = ContentAnalyzer()
        result = analyzer.analyze_content("TODO: implement the login feature")
        assert result["actionable"] is True


# =============================================================================
# Short-term Store Tests
# =============================================================================


class TestShortTermStore:
    """Tests for ShortTermStore class."""

    def test_add_message(self) -> None:
        """Test adding a message."""
        store = ShortTermStore(capacity=10)
        memory = store.add("Test message")
        assert memory.content == "Test message"
        assert len(store) == 1

    def test_capacity_limit(self) -> None:
        """Test capacity limit enforcement."""
        store = ShortTermStore(capacity=3)
        for i in range(5):
            store.add(f"Message {i}")
        assert len(store) == 3

    def test_get_recent(self) -> None:
        """Test getting recent messages."""
        store = ShortTermStore(capacity=10)
        for i in range(5):
            store.add(f"Message {i}")
        recent = store.get_recent(3)
        assert len(recent) == 3
        assert recent[-1].content == "Message 4"

    def test_get_by_id(self) -> None:
        """Test getting message by ID."""
        store = ShortTermStore(capacity=10)
        memory = store.add("Test message")
        retrieved = store.get(memory.id)
        assert retrieved is not None
        assert retrieved.content == "Test message"

    def test_clear(self) -> None:
        """Test clearing store."""
        store = ShortTermStore(capacity=10)
        store.add("Test")
        store.clear()
        assert len(store) == 0


# =============================================================================
# Working Store Tests
# =============================================================================


class TestWorkingStore:
    """Tests for WorkingStore class."""

    def test_add_context(self) -> None:
        """Test adding task context."""
        store = WorkingStore(capacity=5, ttl_hours=1)
        memory = store.add("task-1", "Context content")
        assert memory.task_id == "task-1"
        assert memory.content == "Context content"

    def test_get_by_task(self) -> None:
        """Test getting contexts by task ID."""
        store = WorkingStore(capacity=5, ttl_hours=1)
        store.add("task-1", "Context 1")
        store.add("task-1", "Context 2")
        store.add("task-2", "Context 3")

        task1_contexts = store.get_by_task("task-1")
        assert len(task1_contexts) == 2

    def test_capacity_limit(self) -> None:
        """Test capacity limit."""
        store = WorkingStore(capacity=2, ttl_hours=1)
        store.add("task-1", "Context 1")
        store.add("task-2", "Context 2")
        store.add("task-3", "Context 3")
        assert len(store) == 2

    def test_extend_ttl(self) -> None:
        """Test extending TTL."""
        store = WorkingStore(capacity=5, ttl_hours=1)
        memory = store.add("task-1", "Context")
        original_expires = memory.expires_at
        store.extend_ttl(memory.id, hours=24)
        memory_after = store.get(memory.id)
        assert memory_after is not None
        assert memory_after.expires_at is not None
        assert original_expires is not None
        assert memory_after.expires_at > original_expires


# =============================================================================
# Tiered Memory Manager Tests
# =============================================================================


class TestTieredMemoryManager:
    """Tests for TieredMemoryManager class."""

    def test_initialization(self) -> None:
        """Test manager initialization."""
        manager = TieredMemoryManager(user_id="test-user", mem0_enabled=False)
        assert manager.user_id == "test-user"
        assert not manager.is_mem0_enabled

    def test_add_message(self) -> None:
        """Test adding message to short-term memory."""
        manager = TieredMemoryManager(mem0_enabled=False)
        memory = manager.add_message("Test message")
        assert memory.content == "Test message"
        assert len(manager.short_term) == 1

    def test_add_message_with_category(self) -> None:
        """Test adding message with explicit category."""
        manager = TieredMemoryManager(mem0_enabled=False)
        memory = manager.add_message(
            "Design decision: use microservices",
            category=MemoryCategory.DECISION,
        )
        assert memory.category == MemoryCategory.DECISION
        assert memory.importance_score == 0.8

    def test_add_task_context(self) -> None:
        """Test adding task context to working memory."""
        manager = TieredMemoryManager(mem0_enabled=False)
        memory = manager.add_task_context("task-1", "Working on feature X")
        assert memory.task_id == "task-1"
        assert memory.category == MemoryCategory.TASK

    def test_get_recent_messages(self) -> None:
        """Test getting recent messages."""
        manager = TieredMemoryManager(mem0_enabled=False)
        for i in range(5):
            manager.add_message(f"Message {i}")
        recent = manager.get_recent_messages(3)
        assert len(recent) == 3

    def test_get_task_context(self) -> None:
        """Test getting task context."""
        manager = TieredMemoryManager(mem0_enabled=False)
        manager.add_task_context("task-1", "Context 1")
        manager.add_task_context("task-1", "Context 2")
        contexts = manager.get_task_context("task-1")
        assert len(contexts) == 2

    def test_apply_feedback(self) -> None:
        """Test applying feedback to memory."""
        manager = TieredMemoryManager(mem0_enabled=False)
        memory = manager.add_message("Test message")
        initial_score = memory.importance_score
        new_score = manager.apply_feedback(memory.id, FeedbackSignal.THUMBS_UP)
        assert new_score is not None
        assert new_score > initial_score

    def test_get_memory_context(self) -> None:
        """Test getting formatted memory context."""
        manager = TieredMemoryManager(mem0_enabled=False)
        manager.add_message("Recent message 1")
        manager.add_message("Recent message 2")
        manager.add_task_context("task-1", "Task context")

        context = manager.get_memory_context("test query")
        assert "Recent Context" in context
        assert "Active Tasks" in context

    def test_clear_session(self) -> None:
        """Test clearing session."""
        manager = TieredMemoryManager(mem0_enabled=False)
        manager.add_message("Test")
        manager.clear_session()
        assert len(manager.short_term) == 0

    def test_get_stats(self) -> None:
        """Test getting memory stats."""
        manager = TieredMemoryManager(mem0_enabled=False)
        manager.add_message("Test")
        stats = manager.get_stats()
        assert stats["short_term_count"] == 1
        assert not stats["long_term_enabled"]


class TestMemorySearchResult:
    """Tests for MemorySearchResult dataclass."""

    def test_calculate_relevance(self) -> None:
        """Test relevance calculation."""
        memory = Memory(
            id="test",
            content="Test",
            tier=MemoryTier.LONG_TERM,
            importance_score=0.7,
        )
        result = MemorySearchResult(
            memory=memory,
            similarity_score=0.8,
            decay_factor=0.9,
        )
        relevance = result.calculate_relevance()
        # 0.5*0.8 + 0.2*0.9 + 0.3*0.7 = 0.4 + 0.18 + 0.21 = 0.79
        assert 0.78 <= relevance <= 0.80


# =============================================================================
# Integration Tests
# =============================================================================


class TestTieredMemoryIntegration:
    """Integration tests for the tiered memory system."""

    def test_full_workflow_without_mem0(self) -> None:
        """Test complete workflow without Mem0."""
        manager = TieredMemoryManager(
            config=TieredMemoryConfig(
                short_term_capacity=50,
                working_memory_capacity=5,
            ),
            user_id="integration-test",
            mem0_enabled=False,
        )

        # Add various types of content
        msg1 = manager.add_message("We decided to use React", category=MemoryCategory.DECISION)
        msg2 = manager.add_message("```python\ndef hello(): pass```")
        manager.add_task_context("task-1", "Working on auth module")

        # Verify importance scores
        assert msg1.importance_score == 0.8  # Decision
        assert msg2.importance_score == 0.5  # Code

        # Apply feedback
        manager.apply_feedback(msg1.id, FeedbackSignal.THUMBS_UP)

        # Get context
        context = manager.get_memory_context("query")
        assert len(context) > 0

        # Verify stats
        stats = manager.get_stats()
        assert stats["short_term_count"] == 2
        assert stats["working_count"] == 1

    def test_memory_tier_separation(self) -> None:
        """Test that memories are properly separated by tier."""
        manager = TieredMemoryManager(mem0_enabled=False)

        # Add to different tiers
        short_mem = manager.add_message("Short term content")
        working_mem = manager.add_task_context("task-1", "Working content")

        assert short_mem.tier == MemoryTier.SHORT_TERM
        assert working_mem.tier == MemoryTier.WORKING

        # Verify retrieval
        assert manager.short_term.get(short_mem.id) is not None
        assert manager.working.get(working_mem.id) is not None


@pytest.mark.asyncio
class TestAsyncOperations:
    """Tests for async operations."""

    async def test_search_all_tiers_no_mem0(self) -> None:
        """Test searching all tiers without Mem0."""
        manager = TieredMemoryManager(mem0_enabled=False)
        manager.add_message("Python decorators are useful")
        manager.add_task_context("task-1", "Implementing decorator pattern")

        results = await manager.search_all_tiers("decorator")
        assert len(results) >= 2

    async def test_promote_memory(self) -> None:
        """Test promoting memory (without Mem0, returns None)."""
        manager = TieredMemoryManager(mem0_enabled=False)
        memory = manager.add_message("Important decision")

        result = await manager.promote_to_long_term(memory.id)
        # Without Mem0, promotion returns None
        assert result is None
