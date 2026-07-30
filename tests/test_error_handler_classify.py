"""P3 T3.1 错误分类器测试（从 AgentController 拆出的纯逻辑）。"""

from __future__ import annotations

import asyncio

import pytest

from mini_opencode.cli.controllers.error_handler import (
    ErrorCategory,
    classify_error,
    format_user_error,
    get_error_advice,
)


class TestClassifyError:
    @pytest.mark.parametrize(
        "message,expected",
        [
            ("Error 401 Unauthorized", ErrorCategory.AUTH),
            ("Invalid API key provided", ErrorCategory.AUTH),
            ("403 Forbidden", ErrorCategory.AUTH),
            ("429 Too Many Requests", ErrorCategory.RATE_LIMIT),
            ("rate limit exceeded", ErrorCategory.RATE_LIMIT),
            ("quota exceeded for this month", ErrorCategory.RATE_LIMIT),
            ("This model's maximum context length is 8192 tokens", ErrorCategory.CONTEXT_LENGTH),
            ("token limit reached", ErrorCategory.CONTEXT_LENGTH),
            ("Connection timed out", ErrorCategory.NETWORK),
            ("network unreachable", ErrorCategory.NETWORK),
            ("Some completely unexpected failure", ErrorCategory.UNKNOWN),
        ],
    )
    def test_keyword_classification(self, message: str, expected: ErrorCategory) -> None:
        assert classify_error(ValueError(message)) == expected

    def test_cancelled_error(self) -> None:
        assert classify_error(asyncio.CancelledError()) == ErrorCategory.CANCELLED

    def test_keyboard_interrupt(self) -> None:
        assert classify_error(KeyboardInterrupt()) == ErrorCategory.CANCELLED

    def test_priority_auth_over_network(self) -> None:
        # "401" (auth) 优先于 "timeout" (network)
        assert classify_error(ValueError("401 after timeout")) == ErrorCategory.AUTH

    def test_tool_category(self) -> None:
        assert classify_error(RuntimeError("tool_call failed")) == ErrorCategory.TOOL


class TestErrorAdvice:
    def test_advice_has_hint(self) -> None:
        advice = get_error_advice(ValueError("401 unauthorized"))
        assert advice.category == ErrorCategory.AUTH
        assert advice.hint

    def test_every_category_has_hint(self) -> None:
        for cat in ErrorCategory:
            # 构造能命中该类别的错误或直接查表
            advice = get_error_advice(ValueError(cat.value))
            assert advice.hint


class TestFormatUserError:
    def test_includes_category_and_message(self) -> None:
        out = format_user_error(ValueError("429 rate limit"))
        assert "[rate_limit]" in out
        assert "429 rate limit" in out

    def test_empty_message_falls_back_to_type(self) -> None:
        out = format_user_error(RuntimeError())
        assert "RuntimeError" in out

    def test_unknown_category(self) -> None:
        out = format_user_error(ValueError("weird"))
        assert "[unknown]" in out
