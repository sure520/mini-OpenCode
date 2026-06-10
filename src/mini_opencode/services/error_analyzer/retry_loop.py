"""Self-healing retry loop for automatic error recovery."""

from __future__ import annotations

from dataclasses import dataclass, field

import structlog

from mini_opencode.services.error_analyzer.classifier import (
    ErrorAnalysis,
    ErrorClassifier,
)

logger = structlog.get_logger(__name__)

_MAX_RETRIES = 3
_BASE_DELAY = 1.0
_MAX_DELAY = 10.0


@dataclass
class RetryAttempt:
    attempt: int
    error_analysis: ErrorAnalysis
    was_retried: bool
    success: bool = False
    elapsed_ms: float = 0.0


@dataclass
class RetryResult:
    attempts: list[RetryAttempt] = field(default_factory=list)
    final_success: bool = False
    total_elapsed_ms: float = 0.0

    @property
    def retry_count(self) -> int:
        return sum(1 for a in self.attempts if a.was_retried)


class SelfHealingRetryLoop:
    """Manages retry state with exponential backoff and iteration limits.

    Determines whether an error is retryable, injects fix context,
    and tracks retry attempts.
    """

    def __init__(
        self,
        max_retries: int = _MAX_RETRIES,
        base_delay: float = _BASE_DELAY,
        max_delay: float = _MAX_DELAY,
    ) -> None:
        self._classifier = ErrorClassifier()
        self._max_retries = max_retries
        self._base_delay = base_delay
        self._max_delay = max_delay
        self._attempts: list[RetryAttempt] = []

    @property
    def attempts(self) -> list[RetryAttempt]:
        return list(self._attempts)

    @property
    def current_attempt(self) -> int:
        return len(self._attempts)

    @property
    def can_retry(self) -> bool:
        return self.current_attempt < self._max_retries

    @property
    def last_analysis(self) -> ErrorAnalysis | None:
        if self._attempts:
            return self._attempts[-1].error_analysis
        return None

    def classify_error(self, error_text: str) -> ErrorAnalysis:
        """Classify an error and determine if it should be retried."""
        analysis = self._classifier.classify(error_text)
        self._attempts.append(
            RetryAttempt(
                attempt=self.current_attempt + 1,
                error_analysis=analysis,
                was_retried=False,
            )
        )
        return analysis

    def should_retry(self, analysis: ErrorAnalysis) -> bool:
        """Decide whether to retry based on the error analysis."""
        if not self.can_retry:
            return False
        if not analysis.is_retryable:
            logger.info(
                "self_healing.not_retryable",
                category=analysis.category.value,
                summary=analysis.summary,
            )
            return False
        return True

    def mark_retried(self) -> None:
        """Mark the last attempt as having been retried."""
        if self._attempts:
            self._attempts[-1].was_retried = True

    def mark_success(self, attempt_index: int = -1) -> None:
        """Mark an attempt as successful."""
        if self._attempts:
            self._attempts[attempt_index].success = True

    def get_fix_prompt(self, analysis: ErrorAnalysis | None = None) -> str:
        """Generate a fix prompt for the LLM."""
        target = analysis or self.last_analysis
        if target is None:
            return ""
        return self._classifier.generate_fix_prompt(target)

    def build_retry_context(self, original_command: str) -> str:
        """Build a context message for retry with iteration info."""
        analysis = self.last_analysis
        if analysis is None:
            return ""

        parts = [
            f"\n[Self-Healing Attempt {self.current_attempt}/{self._max_retries}]\n",
            f"Previous command `{original_command[:200]}` failed.\n",
            self.get_fix_prompt(analysis),
        ]
        return "".join(parts)

    def reset(self) -> None:
        self._attempts.clear()

    def to_result(self) -> RetryResult:
        final_success = any(a.success for a in self._attempts)
        total_ms = sum(a.elapsed_ms for a in self._attempts)
        return RetryResult(
            attempts=list(self._attempts),
            final_success=final_success,
            total_elapsed_ms=total_ms,
        )


def extract_command_from_tool_call(tool_call: dict[str, object]) -> str | None:
    """Extract the command string from a tool call dict."""
    if isinstance(tool_call, dict):
        if tool_call.get("name") in ("bash", "terminal", "shell"):
            args = tool_call.get("args", {})
            if isinstance(args, dict):
                cmd = args.get("command", "")
                return cmd if cmd else None
    return None


def is_bash_error(output: str) -> bool:
    """Quick check if a bash output contains an error."""
    if not output:
        return False
    lower = output.lower()
    error_signals = [
        "error:", "error ", "exception:", "traceback", "fail",
        "failed", "command not found", "no such file", "permission denied",
        "cannot", "fatal:", "syntaxerror", "typeerror", "not a git repository",
    ]
    return any(sig in lower for sig in error_signals)
