"""Tests for error analyzer and self-healing retry loop."""

import pytest

from mini_opencode.services.error_analyzer.classifier import (
    ErrorAnalysis,
    ErrorCategory,
    ErrorClassifier,
)
from mini_opencode.services.error_analyzer.patterns import (
    extract_file_location,
    is_retryable,
)
from mini_opencode.services.error_analyzer.retry_loop import (
    SelfHealingRetryLoop,
    extract_command_from_tool_call,
    is_bash_error,
)


class TestIsRetryable:
    def test_syntax_is_retryable(self) -> None:
        assert is_retryable("SYNTAX") is True

    def test_type_is_retryable(self) -> None:
        assert is_retryable("TYPE") is True

    def test_import_is_retryable(self) -> None:
        assert is_retryable("IMPORT") is True

    def test_network_is_not_retryable(self) -> None:
        assert is_retryable("NETWORK") is False

    def test_permission_is_not_retryable(self) -> None:
        assert is_retryable("PERMISSION") is False

    def test_unknown_is_not_retryable(self) -> None:
        assert is_retryable("UNKNOWN") is False


class TestExtractFileLocation:
    def test_python_traceback(self) -> None:
        err = 'File "/app/main.py", line 42, in run\n    raise ValueError("bad")'
        path, lineno = extract_file_location(err)
        assert path == "/app/main.py"
        assert lineno == 42

    def test_rust_error(self) -> None:
        err = "error[E0308]: mismatched types\n --> src/main.rs:42:10"
        path, lineno = extract_file_location(err)
        assert path == "src/main.rs"
        assert lineno == 42

    def test_go_error(self) -> None:
        err = "./main.go:42:10: undefined: foo"
        path, lineno = extract_file_location(err)
        assert path == "./main.go"
        assert lineno == 42

    def test_no_location(self) -> None:
        path, lineno = extract_file_location("just some random error")
        assert path is None
        assert lineno is None


class TestErrorClassifier:
    def test_classify_python_syntax_error(self) -> None:
        c = ErrorClassifier()
        result = c.classify("SyntaxError: invalid syntax at line 10")
        assert result.category == ErrorCategory.SYNTAX
        assert result.confidence > 0.5
        assert result.language == "python"

    def test_classify_python_type_error(self) -> None:
        c = ErrorClassifier()
        result = c.classify("TypeError: unsupported operand type(s) for +: 'int' and 'str'")
        assert result.category == ErrorCategory.TYPE

    def test_classify_python_import_error(self) -> None:
        c = ErrorClassifier()
        result = c.classify("ModuleNotFoundError: No module named 'requests'")
        assert result.category == ErrorCategory.IMPORT

    def test_classify_permission_error(self) -> None:
        c = ErrorClassifier()
        result = c.classify("Permission denied: /root/config.yaml")
        assert result.category in (ErrorCategory.PERMISSION, ErrorCategory.NOT_FOUND)

    def test_classify_network_error(self) -> None:
        c = ErrorClassifier()
        result = c.classify("Connection refused: connect to localhost:8080")
        assert result.category == ErrorCategory.NETWORK

    def test_classify_file_not_found(self) -> None:
        c = ErrorClassifier()
        result = c.classify("No such file or directory: /tmp/data.json")
        assert result.category == ErrorCategory.NOT_FOUND

    def test_classify_file_not_found_python(self) -> None:
        c = ErrorClassifier()
        result = c.classify("FileNotFoundError: [Errno 2] No such file or directory: 'test.txt'")
        assert result.category == ErrorCategory.NOT_FOUND

    def test_classify_with_file_location(self) -> None:
        c = ErrorClassifier()
        error = (
            'Traceback (most recent call last):\n'
            '  File "/app/main.py", line 42, in run\n'
            "TypeError: 'NoneType' object is not callable"
        )
        result = c.classify(error)
        assert result.file_path == "/app/main.py"
        assert result.line_number == 42

    def test_classify_empty_error(self) -> None:
        c = ErrorClassifier()
        result = c.classify("")
        assert result.category == ErrorCategory.UNKNOWN
        assert result.confidence == 0.0

    def test_classify_unknown_error(self) -> None:
        c = ErrorClassifier()
        result = c.classify("xyzzy foo bar baz quux")
        assert result.category == ErrorCategory.UNKNOWN

    def test_generate_fix_prompt(self) -> None:
        c = ErrorClassifier()
        analysis = ErrorAnalysis(
            category=ErrorCategory.TYPE,
            confidence=0.9,
            summary="Type error: int + str",
            suggestion="Cast str to int before adding.",
            file_path="/app/main.py",
            line_number=42,
            language="python",
            original_error="TypeError: unsupported operand type(s) for +: 'int' and 'str'",
        )
        prompt = c.generate_fix_prompt(analysis)
        assert "Type error" in prompt
        assert "/app/main.py:42" in prompt
        assert "Cast str to int" in prompt

    def test_retryable_categories(self) -> None:
        c = ErrorClassifier()
        syntax = c.classify("SyntaxError: invalid syntax")
        assert syntax.is_retryable is True

        type_err = c.classify("TypeError: ...")
        assert type_err.is_retryable is True

        net = c.classify("Connection refused")
        assert net.is_retryable is False

    def test_python_assertion_error(self) -> None:
        c = ErrorClassifier()
        result = c.classify("AssertionError: expected 1, got 2")
        assert result.category == ErrorCategory.ASSERTION

    def test_command_not_found(self) -> None:
        c = ErrorClassifier()
        result = c.classify("bash: pytho: command not found")
        assert result.category == ErrorCategory.NOT_FOUND

    def test_git_fatal_error(self) -> None:
        c = ErrorClassifier()
        result = c.classify("fatal: not a git repository")
        assert result.category == ErrorCategory.NOT_FOUND

    def test_confidence_scoring(self) -> None:
        c = ErrorClassifier()
        # Error at the TOP is higher confidence
        top = c.classify("SyntaxError: bad token\n... lots of extra text here ...")
        bottom = c.classify("... lots of leading text ...\nSyntaxError: bad token")
        assert top.confidence > 0.0
        assert bottom.confidence > 0.0


class TestSelfHealingRetryLoop:
    def test_initial_state(self) -> None:
        loop = SelfHealingRetryLoop(max_retries=3)
        assert loop.can_retry is True
        assert loop.current_attempt == 0
        assert loop.attempts == []

    def test_classify_and_retry_flow(self) -> None:
        loop = SelfHealingRetryLoop(max_retries=3)
        analysis = loop.classify_error("SyntaxError: invalid syntax")
        assert analysis.category == ErrorCategory.SYNTAX
        assert loop.current_attempt == 1
        assert loop.should_retry(analysis) is True

    def test_no_retry_network_error(self) -> None:
        loop = SelfHealingRetryLoop(max_retries=3)
        analysis = loop.classify_error("Connection refused")
        assert loop.should_retry(analysis) is False

    def test_max_retries_exceeded(self) -> None:
        loop = SelfHealingRetryLoop(max_retries=2)
        analysis = ErrorAnalysis(
            category=ErrorCategory.SYNTAX, confidence=0.9, summary="err",
            original_error="err",
        )
        assert loop.should_retry(analysis) is True
        # Manually simulate attempts
        loop._attempts = [
            type('_', (), {'was_retried': True, 'error_analysis': analysis, 'success': False})(),
            type('_', (), {'was_retried': True, 'error_analysis': analysis, 'success': False})(),
        ]
        assert loop.can_retry is False

    def test_mark_retried(self) -> None:
        loop = SelfHealingRetryLoop(max_retries=3)
        loop.classify_error("TypeError: ...")
        loop.mark_retried()
        assert loop.attempts[0].was_retried is True

    def test_mark_success(self) -> None:
        loop = SelfHealingRetryLoop(max_retries=3)
        loop.classify_error("TypeError: ...")
        loop.mark_success()
        assert loop.attempts[0].success is True

    def test_build_retry_context(self) -> None:
        loop = SelfHealingRetryLoop(max_retries=3)
        loop.classify_error("SyntaxError: invalid syntax at line 10")
        context = loop.build_retry_context("python main.py")
        assert "Self-Healing" in context
        assert "python main.py" in context
        assert "1/3" in context

    def test_get_fix_prompt(self) -> None:
        loop = SelfHealingRetryLoop(max_retries=3)
        loop.classify_error("TypeError: int + str")
        prompt = loop.get_fix_prompt()
        assert "Type error" in prompt

    def test_reset(self) -> None:
        loop = SelfHealingRetryLoop(max_retries=3)
        loop.classify_error("TypeError: ...")
        loop.reset()
        assert loop.current_attempt == 0
        assert loop.attempts == []

    def test_to_result(self) -> None:
        loop = SelfHealingRetryLoop(max_retries=3)
        loop.classify_error("TypeError: ...")
        loop.mark_success()
        result = loop.to_result()
        assert result.final_success is True
        assert result.retry_count == 0

    def test_to_result_with_retries(self) -> None:
        loop = SelfHealingRetryLoop(max_retries=3)
        loop.classify_error("TypeError: first")
        loop.mark_retried()
        loop.classify_error("TypeError: second")
        loop.mark_retried()
        loop.classify_error("TypeError: third")
        result = loop.to_result()
        assert result.final_success is False
        assert result.retry_count == 2


class TestExtractCommand:
    def test_extract_bash_command(self) -> None:
        tc = {"name": "bash", "args": {"command": "pytest tests/"}}
        assert extract_command_from_tool_call(tc) == "pytest tests/"

    def test_extract_non_bash_tool(self) -> None:
        tc = {"name": "read", "args": {"path": "/tmp/file.txt"}}
        assert extract_command_from_tool_call(tc) is None

    def test_extract_missing_args(self) -> None:
        tc = {"name": "bash", "args": {}}
        assert extract_command_from_tool_call(tc) is None


class TestIsBashError:
    def test_error_output(self) -> None:
        assert is_bash_error("error: something went wrong") is True

    def test_traceback(self) -> None:
        assert is_bash_error("Traceback (most recent call last):") is True

    def test_success_output(self) -> None:
        assert is_bash_error("file1.txt\nfile2.txt\n") is False

    def test_empty_output(self) -> None:
        assert is_bash_error("") is False

    def test_command_not_found(self) -> None:
        assert is_bash_error("command not found: pytho") is True
