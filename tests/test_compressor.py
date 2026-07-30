"""Tests for ContextCompressor — pure helpers and internal compaction logic.

Covers token/content estimation, tool-arg truncation, anti-thrash compression
gating, 3-pass tool-result pruning, summary budget/prompt building, and reset.
The LLM summarization call itself is out of scope (needs a model).
"""

from __future__ import annotations

import json

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from mini_opencode.services.memory.compressor import (
    _CHARS_PER_TOKEN,
    _IMAGE_CHAR_EQUIVALENT,
    _MIN_SUMMARY_TOKENS,
    _PRUNED_TOOL_PLACEHOLDER,
    ContextCompressor,
    _content_length,
    _estimate_tokens,
    _truncate_tool_call_args,
)


class TestContentLength:
    def test_plain_string(self) -> None:
        assert _content_length("hello") == 5

    def test_list_of_strings(self) -> None:
        assert _content_length(["ab", "cde"]) == 5

    def test_text_blocks(self) -> None:
        assert _content_length([{"type": "text", "text": "abcd"}]) == 4

    def test_image_block_counted_as_equivalent(self) -> None:
        assert _content_length([{"type": "image_url"}]) == _IMAGE_CHAR_EQUIVALENT

    def test_none_content(self) -> None:
        assert _content_length(None) == 0


class TestEstimateTokens:
    def test_from_int(self) -> None:
        assert _estimate_tokens(40) == 40 // _CHARS_PER_TOKEN

    def test_from_string(self) -> None:
        assert _estimate_tokens("a" * 40) == 10


class TestTruncateToolCallArgs:
    def test_shrinks_long_string(self) -> None:
        args = json.dumps({"content": "x" * 500})
        out = _truncate_tool_call_args(args, head_chars=100)
        parsed = json.loads(out)
        assert parsed["content"].endswith("...[truncated]")
        assert len(parsed["content"]) < 500

    def test_short_string_untouched(self) -> None:
        args = json.dumps({"path": "/a.py"})
        assert json.loads(_truncate_tool_call_args(args))["path"] == "/a.py"

    def test_invalid_json_returned_as_is(self) -> None:
        assert _truncate_tool_call_args("not json") == "not json"

    def test_nested_structures(self) -> None:
        args = json.dumps({"outer": {"inner": ["y" * 300]}})
        out = json.loads(_truncate_tool_call_args(args, head_chars=50))
        assert out["outer"]["inner"][0].endswith("...[truncated]")


class TestShouldCompress:
    def test_below_threshold(self) -> None:
        c = ContextCompressor(context_length=128_000, threshold_percent=0.5)
        assert c.should_compress(c.threshold_tokens - 1) is False

    def test_at_threshold(self) -> None:
        c = ContextCompressor(context_length=128_000, threshold_percent=0.5)
        assert c.should_compress(c.threshold_tokens) is True

    def test_anti_thrash_skips_after_two_ineffective(self) -> None:
        c = ContextCompressor(context_length=128_000)
        c._ineffective_compression_count = 2
        assert c.should_compress(c.threshold_tokens + 10_000) is False


class TestPruneOldToolResults:
    def _compressor(self) -> ContextCompressor:
        # Small tail budget so most messages are prunable
        c = ContextCompressor(context_length=32_000, threshold_percent=0.5)
        c.tail_token_budget = 10
        return c

    def test_empty_passthrough(self) -> None:
        assert self._compressor()._prune_old_tool_results([]) == []

    def test_deduplicates_identical_results(self) -> None:
        c = self._compressor()
        big = "SAME OUTPUT " * 60  # > 500 chars, identical
        messages = [
            AIMessage(content="", tool_calls=[{"name": "bash", "args": {}, "id": "t1"}]),
            ToolMessage(content=big, tool_call_id="t1"),
            AIMessage(content="", tool_calls=[{"name": "bash", "args": {}, "id": "t2"}]),
            ToolMessage(content=big, tool_call_id="t2"),
            HumanMessage(content="tail question " + "z" * 100),
        ]
        result = c._prune_old_tool_results(messages)
        placeholders = [m for m in result if isinstance(m, ToolMessage) and m.content == _PRUNED_TOOL_PLACEHOLDER]
        assert len(placeholders) >= 1  # older duplicate pruned

    def test_truncates_large_tool_args(self) -> None:
        c = self._compressor()
        messages = [
            AIMessage(content="", tool_calls=[{"name": "write", "args": {"content": "q" * 800}, "id": "t1"}]),
            ToolMessage(content="ok", tool_call_id="t1"),
            HumanMessage(content="tail " + "z" * 100),
        ]
        result = c._prune_old_tool_results(messages)
        ai = next(m for m in result if isinstance(m, AIMessage))
        args_len = len(json.dumps(ai.tool_calls[0]["args"]))
        assert args_len < 800


class TestSummaryBudgetAndPrompt:
    def test_budget_floor(self) -> None:
        c = ContextCompressor(context_length=128_000)
        assert c._compute_summary_budget(1) == _MIN_SUMMARY_TOKENS

    def test_budget_scales_and_caps(self) -> None:
        c = ContextCompressor(context_length=128_000)
        big = c._compute_summary_budget(100_000)
        assert big <= c.max_summary_tokens

    def test_build_summary_prompt_sections(self) -> None:
        c = ContextCompressor(context_length=128_000)
        prompt = c._build_summary_prompt([HumanMessage(content="do x"), AIMessage(content="done")])
        assert "## Resolved" in prompt
        assert "## Pending" in prompt
        assert "[user]: do x" in prompt
        assert "[assistant]: done" in prompt

    def test_build_summary_prompt_truncates_long(self) -> None:
        c = ContextCompressor(context_length=128_000)
        prompt = c._build_summary_prompt([HumanMessage(content="y" * 5000)])
        assert "...[truncated]" in prompt

    def test_previous_summary_included(self) -> None:
        c = ContextCompressor(context_length=128_000)
        c._previous_summary = "PRIOR SUMMARY"
        prompt = c._build_summary_prompt([HumanMessage(content="x")])
        assert "PRIOR SUMMARY" in prompt


class TestEstimateAndReset:
    def test_estimate_messages_tokens_includes_tool_args(self) -> None:
        c = ContextCompressor(context_length=128_000)
        messages = [
            HumanMessage(content="a" * 40),
            AIMessage(content="", tool_calls=[{"name": "bash", "args": {"command": "b" * 40}, "id": "t"}]),
        ]
        tokens = c._estimate_messages_tokens(messages)
        assert tokens >= 10  # 40 chars / 4 for the human msg, plus tool args

    def test_reset_clears_state(self) -> None:
        c = ContextCompressor(context_length=128_000)
        c._previous_summary = "x"
        c._ineffective_compression_count = 2
        c._compression_count = 5
        c.reset()
        assert c._previous_summary is None
        assert c._ineffective_compression_count == 0
        assert c._compression_count == 0
