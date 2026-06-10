"""Error classification engine for self-healing code loop."""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum

import structlog

from mini_opencode.services.error_analyzer.patterns import (
    ERROR_PATTERNS,
    extract_file_location,
    is_retryable,
)

logger = structlog.get_logger(__name__)


class ErrorCategory(Enum):
    SYNTAX = "syntax"
    TYPE = "type"
    RUNTIME = "runtime"
    ASSERTION = "assertion"
    IMPORT = "import"
    NETWORK = "network"
    PERMISSION = "permission"
    NOT_FOUND = "not_found"
    UNKNOWN = "unknown"


@dataclass
class ErrorAnalysis:
    category: ErrorCategory
    confidence: float
    summary: str
    suggestion: str = ""
    file_path: str | None = None
    line_number: int | None = None
    language: str = "unknown"
    original_error: str = ""

    @property
    def is_retryable(self) -> bool:
        return is_retryable(self.category.value.upper())


class ErrorClassifier:
    """Classify command/compiler/runtime errors for self-healing."""

    def classify(self, error_text: str) -> ErrorAnalysis:
        """Classify an error string into a structured ErrorAnalysis."""
        if not error_text or not error_text.strip():
            return ErrorAnalysis(
                category=ErrorCategory.UNKNOWN,
                confidence=0.0,
                summary="Empty error output",
                original_error=error_text,
            )

        best_match = None
        best_confidence = 0.0
        best_match_text = ""

        for pattern, lang, raw_category in ERROR_PATTERNS:
            m = re.search(pattern, error_text, re.IGNORECASE | re.MULTILINE)
            if m:
                confidence = self._score_match(m, pattern, error_text)
                if confidence > best_confidence:
                    best_confidence = confidence
                    if m.lastindex and m.lastindex >= 1:
                        best_match_text = m.group(1)
                    else:
                        best_match_text = m.group(0)
                    best_match = (raw_category, lang, best_match_text)

        if best_match is None:
            return ErrorAnalysis(
                category=ErrorCategory.UNKNOWN,
                confidence=0.1,
                summary=f"Unrecognized error pattern: {error_text[:200]}",
                original_error=error_text,
            )

        raw_cat, lang, detail = best_match

        try:
            category = ErrorCategory(raw_cat.lower())
        except ValueError:
            category = ErrorCategory.UNKNOWN

        file_path, line_number = extract_file_location(error_text)

        summary = self._build_summary(category, detail, lang)
        suggestion = self._build_suggestion(
            category, detail, lang, file_path, line_number
        )

        return ErrorAnalysis(
            category=category,
            confidence=min(best_confidence, 1.0),
            summary=summary,
            suggestion=suggestion,
            file_path=file_path,
            line_number=line_number,
            language=lang,
            original_error=error_text,
        )

    def generate_fix_prompt(self, analysis: ErrorAnalysis) -> str:
        """Generate a prompt to help the LLM fix the error."""
        parts = [
            "[Self-Healing] The previous command failed with the following error:\n",
            f"```\n{analysis.original_error[:1000]}\n```\n",
            f"Category: {analysis.category.value.upper()}\n",
            f"Summary: {analysis.summary}\n",
        ]
        if analysis.file_path:
            parts.append(f"Location: {analysis.file_path}")
            if analysis.line_number is not None:
                parts.append(f":{analysis.line_number}")
            parts.append("\n")
        if analysis.suggestion:
            parts.append(f"\nSuggestion: {analysis.suggestion}\n")
        parts.append(
            "\nPlease analyze the error and fix the command or code. "
            "Use the corrected command or approach in your response."
        )
        return "".join(parts)

    @staticmethod
    def _score_match(match: re.Match[str], pattern: str, error_text: str) -> float:
        """Score how confident we are in this pattern match."""
        base = 0.8
        # Longer matched groups increase confidence
        matched = match.group(0)
        if len(matched) > 30:
            base += 0.1
        # Earlier matches are more likely to be the root cause
        pos = error_text.find(matched)
        total = max(1, len(error_text))
        if pos >= 0 and pos / total < 0.3:
            base += 0.1
        return base

    @staticmethod
    def _build_summary(category: ErrorCategory, detail: str, language: str) -> str:
        names = {
            ErrorCategory.SYNTAX: "Syntax error",
            ErrorCategory.TYPE: "Type error",
            ErrorCategory.RUNTIME: "Runtime error",
            ErrorCategory.ASSERTION: "Assertion failure",
            ErrorCategory.IMPORT: "Import/module error",
            ErrorCategory.NETWORK: "Network error",
            ErrorCategory.PERMISSION: "Permission error",
            ErrorCategory.NOT_FOUND: "File/command not found",
            ErrorCategory.UNKNOWN: "Unknown error",
        }
        base = names.get(category, "Unknown error")
        return f"[{language}] {base}: {detail[:200]}"

    @staticmethod
    def _build_suggestion(
        category: ErrorCategory,
        detail: str,
        language: str,
        file_path: str | None,
        line_number: int | None,
    ) -> str:
        suggestions = {
            ErrorCategory.SYNTAX: (
                "Fix the syntax error by checking the indicated line."
            ),
            ErrorCategory.TYPE: (
                "Check the argument types and ensure they match "
                "the expected signature."
            ),
            ErrorCategory.IMPORT: (
                "Verify the module/package is installed or "
                "the import path is correct."
            ),
            ErrorCategory.NOT_FOUND: (
                "Check that the file or command path exists "
                "and is spelled correctly."
            ),
            ErrorCategory.PERMISSION: (
                "This is a system permission issue. "
                "Try a different approach or ask the user."
            ),
            ErrorCategory.NETWORK: (
                "This is a network connectivity issue. "
                "Check the URL and your connection."
            ),
            ErrorCategory.RUNTIME: (
                "Check runtime conditions — null values, "
                "resource availability, etc."
            ),
            ErrorCategory.ASSERTION: (
                "Review the assertion condition and verify "
                "the expected vs actual values."
            ),
            ErrorCategory.UNKNOWN: (
                "Review the error output and try an alternative approach."
            ),
        }
        return suggestions.get(category, "")
