"""Error classification for agent-controller failures (P3 T3.1).

将运行时异常归类为可操作的类别并生成面向用户的提示。纯逻辑、无 TUI 依赖，
从庞大的 ``AgentController`` 中拆出以便独立测试与复用。
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from enum import Enum


class ErrorCategory(str, Enum):
    """Actionable error categories for agent runtime failures."""

    AUTH = "auth"                # API key / 认证失败
    RATE_LIMIT = "rate_limit"    # 限流 / 配额
    CONTEXT_LENGTH = "context"   # 上下文超长
    NETWORK = "network"          # 网络 / 连接
    CANCELLED = "cancelled"      # 用户取消
    TOOL = "tool"                # 工具执行失败
    UNKNOWN = "unknown"          # 未分类


@dataclass(frozen=True)
class ErrorAdvice:
    """Classified error with a user-facing hint."""

    category: ErrorCategory
    hint: str


_HINTS: dict[ErrorCategory, str] = {
    ErrorCategory.AUTH: "检查 .env 中的 API Key 是否正确、未过期，且对应 provider 已启用。",
    ErrorCategory.RATE_LIMIT: "已触发速率限制/配额，请稍后重试或切换到备用模型。",
    ErrorCategory.CONTEXT_LENGTH: "上下文超出模型窗口，尝试 /clear 清理会话或触发压缩。",
    ErrorCategory.NETWORK: "网络连接异常，检查代理/网络后重试。",
    ErrorCategory.CANCELLED: "操作已被用户取消。",
    ErrorCategory.TOOL: "工具执行失败，检查参数或改用其它方式。",
    ErrorCategory.UNKNOWN: "发生未预期的错误，查看日志获取详情。",
}

# 关键词 → 类别（按优先级顺序匹配，先命中先返回）
_KEYWORD_RULES: list[tuple[tuple[str, ...], ErrorCategory]] = [
    (("401", "403", "unauthorized", "api key", "api_key", "authentication", "invalid key"), ErrorCategory.AUTH),
    (("429", "rate limit", "rate_limit", "quota", "too many requests"), ErrorCategory.RATE_LIMIT),
    (
        ("context length", "context_length", "maximum context", "token limit", "too many tokens"),
        ErrorCategory.CONTEXT_LENGTH,
    ),
    (("timeout", "timed out", "connection", "network", "unreachable", "getaddrinfo"), ErrorCategory.NETWORK),
    (("cancelled", "canceled", "keyboardinterrupt"), ErrorCategory.CANCELLED),
    (("tool", "toolmessage", "tool_call"), ErrorCategory.TOOL),
]


def classify_error(error: BaseException) -> ErrorCategory:
    """Classify an exception into an :class:`ErrorCategory`.

    Matching is keyword-based over the exception type name and message, in
    priority order (auth → rate limit → context → network → cancelled → tool).
    """
    if isinstance(error, (KeyboardInterrupt, asyncio.CancelledError)):
        return ErrorCategory.CANCELLED

    haystack = f"{type(error).__name__} {error}".lower()
    for keywords, category in _KEYWORD_RULES:
        if any(kw in haystack for kw in keywords):
            return category
    return ErrorCategory.UNKNOWN


def get_error_advice(error: BaseException) -> ErrorAdvice:
    """Classify ``error`` and return category + user-facing hint."""
    category = classify_error(error)
    return ErrorAdvice(category=category, hint=_HINTS[category])


def format_user_error(error: BaseException) -> str:
    """Build a concise, user-facing error line: ``[category] message — hint``."""
    advice = get_error_advice(error)
    message = str(error).strip() or type(error).__name__
    return f"[{advice.category.value}] {message}\n{advice.hint}"
