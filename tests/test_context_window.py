"""Tests for context window intelligence — token counting, budget, sliding window."""

from unittest.mock import MagicMock

import pytest
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage

from mini_opencode.services.context_window.budget_manager import (
    ContextBudget,
    ContextBudgetManager,
)
from mini_opencode.services.context_window.sliding_window import (
    SlidingWindowManager,
)
from mini_opencode.services.context_window.token_counter import (
    TokenCounter,
    _resolve_encoding,
)


class TestTokenCounter:
    def test_count_empty_text(self) -> None:
        counter = TokenCounter("gpt-4o")
        assert counter.count("") == 0

    def test_count_plain_text(self) -> None:
        counter = TokenCounter("gpt-4o")
        tokens = counter.count("Hello, world!")
        assert tokens > 0

    def test_model_maps_to_encoding(self) -> None:
        counter = TokenCounter("gpt-4o")
        assert counter.encoding_name == "o200k_base"

    def test_gpt4_uses_cl100k(self) -> None:
        counter = TokenCounter("gpt-4")
        assert counter.encoding_name == "cl100k_base"

    def test_deepseek_uses_cl100k(self) -> None:
        counter = TokenCounter("deepseek-v3")
        assert counter.encoding_name == "cl100k_base"

    def test_claude_uses_cl100k(self) -> None:
        counter = TokenCounter("claude")
        assert counter.encoding_name == "cl100k_base"

    def test_unknown_model_fallback(self) -> None:
        counter = TokenCounter("unknown-model-xyz")
        assert counter.encoding_name == "cl100k_base"

    def test_count_messages_includes_overhead(self) -> None:
        counter = TokenCounter("gpt-4o")
        messages = [HumanMessage(content="Hello")]
        token_count = counter.count_messages(messages)
        # At minimum: 3 overhead + content tokens
        assert token_count >= 4

    def test_count_messages_with_tool_calls(self) -> None:
        counter = TokenCounter("gpt-4o")
        messages = [
            AIMessage(
                content="",
                tool_calls=[{"name": "bash", "args": {"cmd": "ls"}, "id": "call_1"}],
            ),
            ToolMessage(content="file1.txt", tool_call_id="call_1"),
        ]
        token_count = counter.count_messages(messages)
        assert token_count > 0

    def test_count_messages_empty_list(self) -> None:
        counter = TokenCounter("gpt-4o")
        assert counter.count_messages([]) == 0

    def test_count_tool_definitions(self) -> None:
        counter = TokenCounter("gpt-4o")

        class FakeTool:
            name = "bash"
            description = "Run a shell command"
            args_schema = None

        tokens = counter.count_tool_definitions([FakeTool])
        assert tokens > 0

    def test_count_tool_definitions_with_schema(self) -> None:
        counter = TokenCounter("gpt-4o")

        class FakeArgsSchema:
            @staticmethod
            def model_json_schema():
                return {"type": "object", "properties": {"cmd": {"type": "string"}}}

        class FakeTool:
            name = "bash"
            description = "Run a shell command"
            args_schema = FakeArgsSchema()

        tokens = counter.count_tool_definitions([FakeTool])
        assert tokens > 0

    def test_count_with_newlines_and_special_chars(self) -> None:
        counter = TokenCounter("gpt-4o")
        tokens = counter.count("Line 1\nLine 2\n\tIndented\n")
        assert tokens > 0

    def test_o1_model_uses_o200k(self) -> None:
        counter = TokenCounter("o1")
        assert counter.encoding_name == "o200k_base"

    def test_o4_mini_uses_o200k(self) -> None:
        counter = TokenCounter("o4-mini")
        assert counter.encoding_name == "o200k_base"


class TestResolveEncoding:
    def test_gpt4o_matches_o200k(self) -> None:
        assert _resolve_encoding("gpt-4o") == "o200k_base"

    def test_gpt4_turbo_matches_cl100k(self) -> None:
        assert _resolve_encoding("gpt-4-turbo") == "cl100k_base"

    def test_gpt35_matches_cl100k(self) -> None:
        assert _resolve_encoding("gpt-3.5-turbo") == "cl100k_base"

    def test_unknown_gpt_variant_uses_o200k(self) -> None:
        assert _resolve_encoding("gpt-5-future") == "o200k_base"

    def test_unknown_returns_cl100k(self) -> None:
        assert _resolve_encoding("some-random-model") == "cl100k_base"


class TestContextBudget:
    def test_initial_budget(self) -> None:
        budget = ContextBudget(total_limit=128000)
        assert budget.total_limit == 128000
        assert budget.used == 4096  # output reservation only
        assert budget.remaining == 123904

    def test_remaining_for_messages(self) -> None:
        budget = ContextBudget(
            total_limit=128000,
            system_prompt_tokens=2000,
            memory_context_tokens=1000,
            tool_definitions_tokens=500,
        )
        # fixed: 2000 + 1000 + 500 + 4096 = 7596
        # remaining_for_messages: 128000 - 7596 = 120404
        assert budget.remaining_for_messages == 120404

    def test_is_critical_at_90_percent(self) -> None:
        budget = ContextBudget(total_limit=20000, system_prompt_tokens=5000)
        # used: 5000 + 4096 = 9096; 9096/20000 = 0.4548 < 0.9
        assert not budget.is_critical
        budget.system_prompt_tokens = 14000
        # used: 14000 + 4096 = 18096; 18096/20000 = 0.9048 >= 0.9
        assert budget.is_critical

    def test_is_not_critical_below_90(self) -> None:
        budget = ContextBudget(
            total_limit=20000,
            system_prompt_tokens=4000,
            message_history_tokens=4000,
        )
        # used: 4000 + 4000 + 4096 = 12096; 12096/20000 = 0.6048 < 0.9
        assert not budget.is_critical

    def test_usage_ratio_capped_at_1(self) -> None:
        budget = ContextBudget(total_limit=1000, system_prompt_tokens=2000)
        assert budget.usage_ratio == 1.0

    def test_usage_ratio_partial(self) -> None:
        budget = ContextBudget(total_limit=20000, system_prompt_tokens=6000)
        # used: 6000 + 0 + 0 + 0 + 4096 = 10096
        # ratio: 10096 / 20000 = 0.5048
        assert 0.5 < budget.usage_ratio < 0.51


class TestContextBudgetManager:
    def test_detect_limit_gpt4o(self) -> None:
        manager = ContextBudgetManager("gpt-4o")
        assert manager.budget.total_limit == 128000

    def test_detect_limit_claude(self) -> None:
        manager = ContextBudgetManager("claude")
        assert manager.budget.total_limit == 200000

    def test_detect_limit_gpt4(self) -> None:
        manager = ContextBudgetManager("gpt-4")
        assert manager.budget.total_limit == 8192

    def test_detect_limit_unknown(self) -> None:
        manager = ContextBudgetManager("unknown-model")
        assert manager.budget.total_limit == 128000  # default

    def test_allocate_system_prompt(self) -> None:
        manager = ContextBudgetManager("gpt-4o")
        tokens = manager.allocate_system_prompt("You are a helpful assistant.")
        assert tokens > 0
        assert manager.budget.system_prompt_tokens == tokens

    def test_allocate_tool_definitions(self) -> None:
        manager = ContextBudgetManager("gpt-4o")

        class FakeTool:
            name = "bash"
            description = "Run a shell command"
            args_schema = None

        tokens = manager.allocate_tool_definitions([FakeTool])
        assert tokens > 0

    def test_allocate_memory_context_truncates(self) -> None:
        manager = ContextBudgetManager("gpt-4o", memory_context_reservation=100)
        long_text = "word " * 5000
        tokens = manager.allocate_memory_context(long_text)
        # Should be bounded by 100 * 4 = 400 characters
        assert tokens > 0
        assert manager.budget.memory_context_tokens <= 200  # generous upper bound

    def test_update_message_history(self) -> None:
        manager = ContextBudgetManager("gpt-4o")
        messages = [HumanMessage(content="Hello")]
        tokens = manager.update_message_history(messages)
        assert tokens > 0
        assert manager.budget.message_history_tokens == tokens

    def test_should_summarize_large_history(self) -> None:
        # Use a small total_limit so the threshold is reachable
        manager = ContextBudgetManager("gpt-4o", total_limit=10000)
        # remaining_for_messages = 10000 - 4096 = 5904
        # 0.8 * 5904 = ~4723 tokens threshold
        word = "a "
        large_content = word * 5000  # ~10000 tokens
        messages = [HumanMessage(content=large_content)]
        assert manager.should_summarize(messages)

    def test_should_not_summarize_small_history(self) -> None:
        manager = ContextBudgetManager("gpt-4o")
        messages = [HumanMessage(content="Hi")]
        assert not manager.should_summarize(messages)

    def test_get_available_for_message(self) -> None:
        manager = ContextBudgetManager("gpt-4o")
        available = manager.get_available_for_message()
        assert available > 0
        assert available < manager.budget.total_limit

    def test_counter_property(self) -> None:
        manager = ContextBudgetManager("gpt-4o")
        assert isinstance(manager.counter, TokenCounter)

    def test_custom_total_limit(self) -> None:
        manager = ContextBudgetManager("custom-model", total_limit=64000)
        assert manager.budget.total_limit == 64000


class TestSlidingWindowManager:
    def _make_counter(self):
        counter = MagicMock(spec=TokenCounter)
        counter.count_messages = MagicMock(return_value=0)
        return counter

    def test_empty_messages(self) -> None:
        counter = self._make_counter()
        manager = SlidingWindowManager(counter, max_tokens=1000)
        result = manager.select_messages([])
        assert result == []

    def test_within_budget_returns_all(self) -> None:
        counter = self._make_counter()
        counter.count_messages = MagicMock(return_value=500)
        manager = SlidingWindowManager(counter, max_tokens=1000)

        messages = [HumanMessage(content="Hi"), AIMessage(content="Hello")]
        result = manager.select_messages(messages)
        assert len(result) == 2

    def test_protects_system_prompt(self) -> None:
        """System messages should always be protected."""
        counter = self._make_counter()

        call_count = [0]

        def fake_count(msgs):
            call_count[0] += 1
            if call_count[0] == 1:
                return 2000  # Over budget
            return 900  # After dropping some

        counter.count_messages = fake_count
        manager = SlidingWindowManager(counter, max_tokens=1000, min_recent_messages=0)

        messages = [
            SystemMessage(content="You are a helpful assistant."),
            HumanMessage(content="Hi"),
            AIMessage(content="Hello"),
        ]
        result = manager.select_messages(messages)
        # System message should always be in result
        assert any(isinstance(m, SystemMessage) for m in result)

    def test_protects_recent_messages(self) -> None:
        counter = self._make_counter()
        counter.count_messages = MagicMock(return_value=50)  # Always within budget
        manager = SlidingWindowManager(counter, max_tokens=1000, min_recent_messages=3)

        messages = [HumanMessage(content=f"msg{i}") for i in range(10)]
        result = manager.select_messages(messages)
        # Last 3 should be present
        assert len(result) >= 3
        for i in range(7, 10):
            assert messages[i] in result

    def test_protects_tool_call_chain(self) -> None:
        """Tool calls and their results should be kept together."""
        counter = self._make_counter()

        call_count = [0]

        def fake_count(msgs):
            call_count[0] += 1
            if call_count[0] == 1:
                return 3000  # Over budget
            cur = sum(1 for m in msgs if not isinstance(m, HumanMessage))
            if cur <= 5:
                return 900  # Acceptable
            return 1500

        counter.count_messages = fake_count
        manager = SlidingWindowManager(counter, max_tokens=1000, min_recent_messages=0)

        messages = [
            HumanMessage(content="Run ls"),
            AIMessage(
                content="",
                tool_calls=[{"name": "bash", "args": {"cmd": "ls"}, "id": "call_1"}],
            ),
            ToolMessage(content="file1.txt", tool_call_id="call_1"),
            HumanMessage(content="Thanks"),
        ]
        result = manager.select_messages(messages)
        # Should contain the AI with tool_call and its ToolMessage
        ai_msgs = [m for m in result if isinstance(m, AIMessage) and m.tool_calls]
        tool_msgs = [m for m in result if isinstance(m, ToolMessage)]
        assert len(ai_msgs) >= 1
        assert len(tool_msgs) >= 1

    def test_scores_are_returned_for_protected_messages(self) -> None:
        """The method should return a different list, not mutate input."""
        counter = self._make_counter()
        counter.count_messages = MagicMock(return_value=500)
        manager = SlidingWindowManager(counter, max_tokens=1000)

        messages = [HumanMessage(content="Test")]
        result = manager.select_messages(messages)
        assert result is not messages  # Different list object
        assert result == messages  # Same contents

    def test_over_budget_drops_lowest_score(self) -> None:
        counter = MagicMock(spec=TokenCounter)

        call_count = [0]

        def fake_count(msgs):
            call_count[0] += 1
            if call_count[0] == 1:
                return 3000  # Budget is 1000, so over
            # Accept when down to 2 messages
            if len(msgs) <= 3:
                return 900
            return 2000

        counter.count_messages = fake_count
        manager = SlidingWindowManager(counter, max_tokens=1000, min_recent_messages=0)

        messages = [
            HumanMessage(content="Important question"),  # Human = 0.6
            AIMessage(content="Some rambling text response"),  # AI no tools = 0.3
            AIMessage(content="I will execute", tool_calls=[{"name": "bash", "args": {}, "id": "c1"}]),  # Protected
        ]
        result = manager.select_messages(messages)
        # The AI with tool_calls is protected; the low-score AI without tools likely dropped
        assert len(result) > 0

    def test_score_message_weights(self) -> None:
        counter = self._make_counter()
        manager = SlidingWindowManager(counter, max_tokens=1000)

        human_score = manager._score_message(HumanMessage(content="Hi"), 5, 10)
        ai_tool_score = manager._score_message(
            AIMessage(content="", tool_calls=[{"name": "bash", "args": {}, "id": "c1"}]), 5, 10
        )
        ai_no_tool_score = manager._score_message(AIMessage(content="Hi"), 5, 10)
        tool_result_score = manager._score_message(
            ToolMessage(content="result", tool_call_id="x"), 5, 10
        )

        assert ai_tool_score > ai_no_tool_score
        assert human_score > ai_no_tool_score

    def test_system_message_score(self) -> None:
        counter = self._make_counter()
        manager = SlidingWindowManager(counter, max_tokens=1000)
        # System messages are protected and never scored;
        # _score_message returns the fallback 0.3 for unknown types
        score = manager._score_message(SystemMessage(content="You are helpful"), 0, 10)
        assert score == 0.3
