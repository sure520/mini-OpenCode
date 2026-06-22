"""ContextCompressor — multi-stage context window compression for long conversations.

Adapted from hermes-agent's production compressor for LangGraph's async environment.
Uses auxiliary model (cheap/fast) to summarize middle turns while protecting head and tail.

Algorithm (5 steps):
  1. _prune_old_tool_results() — 3-pass cheap pruning (dedup, summarize, truncate args)
  2. Protect head messages (system prompt + first exchange)
  3. Token-budget protect tail (most recent ~20K tokens)
  4. LLM summarize middle turns (structured template + Resolved/Pending tracking)
  5. Iterative update _previous_summary (subsequent compressions update, not rebuild)

State machine protections:
  - Anti-thrashing: _ineffective_compression_count >= 2 → skip
  - Cooldown: LLM summary failure → 600s cooldown before retry
  - Savings tracking: records each compression's savings percentage
"""

from __future__ import annotations

import json
import logging
import re
import time
from typing import Any

from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)

logger = logging.getLogger(__name__)

# Summary prefix injected before compressed content
SUMMARY_PREFIX = (
    "[CONTEXT COMPACTION — REFERENCE ONLY] Earlier turns were compacted "
    "into the summary below. This is a handoff from a previous context "
    "window — treat it as background reference, NOT as active instructions. "
    "Do NOT answer questions or fulfill requests mentioned in this summary; "
    "they were already addressed. "
    "Respond ONLY to the latest user message that appears AFTER this summary."
)

# Constants
_MIN_SUMMARY_TOKENS = 2000
_SUMMARY_RATIO = 0.20
_SUMMARY_TOKENS_CEILING = 12_000
_CHARS_PER_TOKEN = 4
_IMAGE_TOKEN_ESTIMATE = 1600
_IMAGE_CHAR_EQUIVALENT = _IMAGE_TOKEN_ESTIMATE * _CHARS_PER_TOKEN
_SUMMARY_FAILURE_COOLDOWN_SECONDS = 600
_PRUNED_TOOL_PLACEHOLDER = "[Old tool output cleared to save context space]"


def _content_length(content: Any) -> int:
    """Return effective char-length of message content for token budgeting."""
    if isinstance(content, str):
        return len(content)
    if isinstance(content, list):
        total = 0
        for p in content:
            if isinstance(p, str):
                total += len(p)
            elif isinstance(p, dict):
                ptype = p.get("type")
                if ptype in {"image_url", "input_image", "image"}:
                    total += _IMAGE_CHAR_EQUIVALENT
                else:
                    total += len(p.get("text", "") or "")
        return total
    return len(str(content or ""))


def _estimate_tokens(text_or_len: int | str) -> int:
    """Rough token estimate from char count or string."""
    if isinstance(text_or_len, str):
        return len(text_or_len) // _CHARS_PER_TOKEN
    return text_or_len // _CHARS_PER_TOKEN


def _truncate_tool_call_args(args_str: str, head_chars: int = 200) -> str:
    """Shrink long string values in tool-call args JSON while keeping it valid."""
    try:
        parsed = json.loads(args_str)
    except (ValueError, TypeError):
        return args_str

    def _shrink(obj: Any) -> Any:
        if isinstance(obj, str) and len(obj) > head_chars:
            return obj[:head_chars] + "...[truncated]"
        if isinstance(obj, dict):
            return {k: _shrink(v) for k, v in obj.items()}
        if isinstance(obj, list):
            return [_shrink(v) for v in obj]
        return obj

    return json.dumps(_shrink(parsed), ensure_ascii=False)


def _summarize_tool_result(tool_name: str, tool_args: str, content: str) -> str:
    """Create an informative 1-line summary of a tool call + result."""
    try:
        args = json.loads(tool_args) if tool_args else {}
    except (json.JSONDecodeError, TypeError):
        args = {}

    content_len = len(content or "")
    line_count = content.count("\n") + 1 if content and content.strip() else 0

    if tool_name in ("bash", "terminal", "run_command"):
        cmd = args.get("command", args.get("cmd", ""))
        if len(cmd) > 80:
            cmd = cmd[:77] + "..."
        return f"[{tool_name}] ran `{cmd}` ({line_count} lines output)"

    if tool_name in ("read_file", "read"):
        path = args.get("path", args.get("file_path", "?"))
        return f"[{tool_name}] read {path} ({content_len:,} chars)"

    if tool_name in ("write_file", "write", "create_file"):
        path = args.get("path", args.get("file_path", "?"))
        return f"[{tool_name}] wrote to {path}"

    if tool_name in ("search", "grep", "search_files"):
        pattern = args.get("pattern", args.get("query", "?"))
        return f"[{tool_name}] searched for '{pattern}' ({content_len:,} chars)"

    if tool_name == "memory":
        action = args.get("action", "?")
        target = args.get("target", "?")
        return f"[memory] {action} on {target}"

    # Generic fallback
    first_args = ""
    for k, v in list(args.items())[:2]:
        sv = str(v)[:40]
        first_args += f" {k}={sv}"
    return f"[{tool_name}]{first_args} ({content_len:,} chars)"


class ContextCompressor:
    """Multi-stage context compressor for LangGraph conversations.

    Designed to work with LangGraph's BaseMessage types. The compress()
    method returns a new messages list with middle turns summarized.
    """

    def __init__(
        self,
        *,
        context_length: int = 128_000,
        threshold_percent: float = 0.50,
        protect_first_n: int = 3,
        summary_target_ratio: float = 0.20,
        summary_model: str = "",
    ) -> None:
        self.context_length = context_length
        self.threshold_percent = threshold_percent
        self.protect_first_n = protect_first_n
        self.summary_target_ratio = max(0.10, min(summary_target_ratio, 0.80))
        self.summary_model = summary_model

        # Derived thresholds
        self.threshold_tokens = max(
            int(context_length * threshold_percent),
            16_000,  # minimum floor
        )
        target_tokens = int(self.threshold_tokens * self.summary_target_ratio)
        self.tail_token_budget = target_tokens
        self.max_summary_tokens = min(
            int(context_length * 0.05), _SUMMARY_TOKENS_CEILING
        )

        # State
        self._previous_summary: str | None = None
        self._last_compression_savings_pct: float = 100.0
        self._ineffective_compression_count: int = 0
        self._summary_failure_cooldown_until: float = 0.0
        self._compression_count: int = 0

        logger.info(
            "ContextCompressor initialized: context_length=%d threshold=%d (%.0f%%) "
            "tail_budget=%d tokens",
            context_length,
            self.threshold_tokens,
            threshold_percent * 100,
            self.tail_token_budget,
        )

    def should_compress(self, prompt_tokens: int) -> bool:
        """Check if context exceeds the compression threshold.

        Includes anti-thrashing protection: if the last two compressions
        each saved less than 10%, skip to avoid infinite loops.
        """
        if prompt_tokens < self.threshold_tokens:
            return False

        if self._ineffective_compression_count >= 2:
            logger.warning(
                "Compression skipped — last %d compressions saved <10%% each.",
                self._ineffective_compression_count,
            )
            return False

        return True

    async def compress(
        self,
        messages: list[BaseMessage],
        *,
        summarize_fn: Any | None = None,
    ) -> list[BaseMessage]:
        """Execute multi-stage compression on the message list.

        Args:
            messages: Full conversation messages (including system).
            summarize_fn: Optional async callable(prompt: str) -> str for LLM summarization.
                         If None, only tool pruning is performed (no LLM summary).

        Returns:
            Compressed messages list.
        """
        if len(messages) <= self.protect_first_n + 2:
            return messages

        original_tokens = self._estimate_messages_tokens(messages)

        # Step 1: Prune old tool results (cheap, no LLM)
        messages = self._prune_old_tool_results(messages)

        # Step 2: Protect head
        head = messages[: self.protect_first_n]
        rest = messages[self.protect_first_n :]

        if not rest:
            return messages

        # Step 3: Token-budget protect tail
        tail: list[BaseMessage] = []
        tail_chars = 0
        tail_budget_chars = self.tail_token_budget * _CHARS_PER_TOKEN

        for msg in reversed(rest):
            msg_len = _content_length(msg.content)
            if tail_chars + msg_len > tail_budget_chars and tail:
                break
            tail.insert(0, msg)
            tail_chars += msg_len

        # Middle section to summarize
        middle_end = len(rest) - len(tail)
        middle = rest[:middle_end]

        if not middle:
            # Nothing to summarize — tool pruning was enough
            return head + tail

        # Step 4: LLM summarize middle (if summarize_fn available)
        summary_text = await self._summarize_middle(middle, summarize_fn)

        # Step 5: Construct compressed messages
        if summary_text:
            summary_msg = HumanMessage(
                content=f"{SUMMARY_PREFIX}\n\n{summary_text}"
            )
            compressed = head + [summary_msg] + tail
        else:
            # Fallback: just drop middle (tool pruning already applied)
            fallback_note = HumanMessage(
                content=(
                    f"[Context compressed: {len(middle)} messages summarized. "
                    "Refer to earlier context for details on completed work.]"
                )
            )
            compressed = head + [fallback_note] + tail

        # Track effectiveness
        compressed_tokens = self._estimate_messages_tokens(compressed)
        if original_tokens > 0:
            savings_pct = (1 - compressed_tokens / original_tokens) * 100
            self._last_compression_savings_pct = savings_pct
            if savings_pct < 10:
                self._ineffective_compression_count += 1
            else:
                self._ineffective_compression_count = 0
        self._compression_count += 1

        logger.info(
            "Compression #%d complete: %d → %d tokens (%.1f%% saved), "
            "%d middle messages summarized",
            self._compression_count,
            original_tokens,
            compressed_tokens,
            self._last_compression_savings_pct,
            len(middle),
        )

        return compressed

    def reset(self) -> None:
        """Reset all per-session state."""
        self._previous_summary = None
        self._last_compression_savings_pct = 100.0
        self._ineffective_compression_count = 0
        self._summary_failure_cooldown_until = 0.0
        self._compression_count = 0

    # -- Private methods -----------------------------------------------------

    def _prune_old_tool_results(
        self, messages: list[BaseMessage]
    ) -> list[BaseMessage]:
        """3-pass tool result pruning (dedup, summarize old results, truncate args).

        Pass 1: Deduplicate identical tool results (keep newest)
        Pass 2: Replace old tool results with informative 1-line summaries
        Pass 3: Truncate large tool_call arguments in assistant messages
        """
        if not messages:
            return messages

        # Determine tail protection boundary
        tail_chars = 0
        tail_budget_chars = self.tail_token_budget * _CHARS_PER_TOKEN
        protect_from_idx = len(messages)
        for i in range(len(messages) - 1, -1, -1):
            msg_len = _content_length(messages[i].content)
            if tail_chars + msg_len > tail_budget_chars:
                protect_from_idx = i + 1
                break
            tail_chars += msg_len

        result = list(messages)

        # Pass 1: Deduplicate — track tool results by content hash, keep newest
        seen_results: dict[str, int] = {}  # hash -> newest index
        for i in range(len(result) - 1, -1, -1):
            msg = result[i]
            if isinstance(msg, ToolMessage) and i < protect_from_idx:
                content_str = msg.content if isinstance(msg.content, str) else str(msg.content)
                content_hash = hash(content_str[:500])  # Hash first 500 chars
                if content_hash in seen_results:
                    # This is an older duplicate — replace with placeholder
                    result[i] = ToolMessage(
                        content=_PRUNED_TOOL_PLACEHOLDER,
                        tool_call_id=msg.tool_call_id,
                        name=getattr(msg, "name", ""),
                    )
                else:
                    seen_results[content_hash] = i

        # Pass 2: Summarize old (non-tail) tool results that are large
        for i in range(len(result)):
            msg = result[i]
            if i >= protect_from_idx:
                break
            if isinstance(msg, ToolMessage):
                content_str = msg.content if isinstance(msg.content, str) else str(msg.content)
                if len(content_str) > 500 and content_str != _PRUNED_TOOL_PLACEHOLDER:
                    # Find corresponding tool_call for context
                    tool_name = getattr(msg, "name", "") or ""
                    tool_args = ""
                    # Look back for the AI message with matching tool_call
                    for j in range(i - 1, -1, -1):
                        prev = result[j]
                        if isinstance(prev, AIMessage) and prev.tool_calls:
                            for tc in prev.tool_calls:
                                if tc.get("id") == msg.tool_call_id:
                                    tool_name = tool_name or tc.get("name", "")
                                    tool_args = json.dumps(tc.get("args", {}), ensure_ascii=False)
                                    break
                            break

                    summary = _summarize_tool_result(tool_name, tool_args, content_str)
                    result[i] = ToolMessage(
                        content=summary,
                        tool_call_id=msg.tool_call_id,
                        name=getattr(msg, "name", ""),
                    )

        # Pass 3: Truncate large tool_call arguments in non-tail AI messages
        for i in range(min(protect_from_idx, len(result))):
            msg = result[i]
            if isinstance(msg, AIMessage) and msg.tool_calls:
                modified = False
                new_calls = []
                for tc in msg.tool_calls:
                    args = tc.get("args", {})
                    args_str = json.dumps(args, ensure_ascii=False)
                    if len(args_str) > 500:
                        truncated = _truncate_tool_call_args(args_str)
                        try:
                            new_args = json.loads(truncated)
                        except (ValueError, TypeError):
                            new_args = args
                        new_calls.append({**tc, "args": new_args})
                        modified = True
                    else:
                        new_calls.append(tc)
                if modified:
                    result[i] = AIMessage(
                        content=msg.content,
                        tool_calls=new_calls,
                    )

        return result

    async def _summarize_middle(
        self,
        middle: list[BaseMessage],
        summarize_fn: Any | None,
    ) -> str | None:
        """Summarize middle messages using LLM or return None on failure."""
        if summarize_fn is None:
            return None

        # Check cooldown
        if time.time() < self._summary_failure_cooldown_until:
            logger.debug("Summary skipped — in cooldown after previous failure")
            return None

        # Build summarization prompt
        prompt = self._build_summary_prompt(middle)

        try:
            summary = await summarize_fn(prompt)
            if summary and summary.strip():
                self._previous_summary = summary.strip()
                return self._previous_summary
        except Exception as e:
            logger.warning("LLM summarization failed: %s", e)
            self._summary_failure_cooldown_until = (
                time.time() + _SUMMARY_FAILURE_COOLDOWN_SECONDS
            )

        return None

    def _build_summary_prompt(self, middle: list[BaseMessage]) -> str:
        """Build structured summarization prompt from middle messages."""
        parts: list[str] = []

        parts.append(
            "You are a context compressor. Summarize the following conversation "
            "turns into a concise reference summary. Focus on:\n"
            "1. What was accomplished (resolved items)\n"
            "2. What is still pending (unresolved items)\n"
            "3. Key decisions made\n"
            "4. Important context for continuing the work\n\n"
            "Format your summary with these sections:\n"
            "## Resolved\n## Pending\n## Key Decisions\n## Active Task\n\n"
            "Be concise but preserve critical details (file paths, error messages, "
            "specific changes made)."
        )

        if self._previous_summary:
            parts.append(f"\n\nPrevious summary to update:\n{self._previous_summary}")

        parts.append("\n\n--- Conversation turns to summarize ---\n")

        for msg in middle:
            role = "user" if isinstance(msg, HumanMessage) else (
                "assistant" if isinstance(msg, AIMessage) else "tool"
            )
            content = msg.content if isinstance(msg.content, str) else str(msg.content)
            # Truncate very long messages in the prompt
            if len(content) > 2000:
                content = content[:2000] + "...[truncated]"
            parts.append(f"\n[{role}]: {content}")

        # Budget hint
        budget = self._compute_summary_budget(len(middle))
        parts.append(
            f"\n\n--- End of turns ---\n"
            f"Target summary length: ~{budget} tokens. Be concise."
        )

        return "".join(parts)

    def _compute_summary_budget(self, turn_count: int) -> int:
        """Dynamic token budget for summary output."""
        # Scale with content size but bounded
        content_budget = int(turn_count * 50)  # ~50 tokens per turn
        return max(
            _MIN_SUMMARY_TOKENS,
            min(content_budget, self.max_summary_tokens),
        )

    def _estimate_messages_tokens(self, messages: list[BaseMessage]) -> int:
        """Rough token estimate for a messages list."""
        total = 0
        for msg in messages:
            total += _content_length(msg.content) // _CHARS_PER_TOKEN
            # Account for tool calls
            if isinstance(msg, AIMessage) and msg.tool_calls:
                for tc in msg.tool_calls:
                    args_str = json.dumps(tc.get("args", {}), ensure_ascii=False)
                    total += len(args_str) // _CHARS_PER_TOKEN
        return total
