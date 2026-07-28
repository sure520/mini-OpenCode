"""Unit tests for grep_tool.

Tests cover:
- Basic search in files_with_matches mode (default)
- Content mode with context and line numbers
- Case insensitive search
- File type and glob filtering
- No matches found (returncode=1)
- Error handling (returncode=2)
- head_limit and offset pagination
- Multiline mode
- Default ignore patterns applied
- Exception handling
"""

from unittest.mock import MagicMock, patch

import pytest
from langchain.tools import ToolRuntime

from mini_opencode.tools.fs.grep import grep_tool

# The @tool decorator wraps the function into a StructuredTool.
# Access the raw function via grep_tool.func for direct testing.
_grep_func = grep_tool.func


@pytest.fixture
def mock_runtime() -> MagicMock:
    """Mock ToolRuntime with empty todos."""
    runtime = MagicMock(spec=ToolRuntime)
    runtime.state = {"todos": []}
    return runtime


@pytest.fixture
def mock_runtime_with_todos() -> MagicMock:
    """Mock ToolRuntime with unfinished todos for reminder testing."""
    todo = MagicMock()
    todo.status = "pending"
    todo.id = 1
    todo.title = "Fix bug"
    runtime = MagicMock(spec=ToolRuntime)
    runtime.state = {"todos": [todo]}
    return runtime


# =============================================================================
# Basic Search Tests
# =============================================================================


class TestGrepBasic:
    """Tests for basic search functionality."""

    @patch("subprocess.run")
    def test_files_with_matches_mode(self, mock_run: MagicMock, mock_runtime: MagicMock) -> None:
        """Test files_with_matches mode returns file paths."""
        mock_run.return_value = MagicMock(
            stdout="src/main.py\nsrc/utils.py\n",
            stderr="",
            returncode=0,
        )

        result = _grep_func(mock_runtime, pattern="def hello", path=".")

        # Verify subprocess.run was called correctly
        mock_run.assert_called_once()
        call_args = mock_run.call_args
        assert call_args[0][0][0] == "rg"
        assert "-l" in call_args[0][0]
        assert "def hello" in call_args[0][0]

        assert "src/main.py" in result
        assert "src/utils.py" in result

    @patch("subprocess.run")
    def test_content_mode_with_line_numbers(self, mock_run: MagicMock, mock_runtime: MagicMock) -> None:
        """Test content mode with line numbers."""
        mock_run.return_value = MagicMock(
            stdout="1:def hello():\n2:    print('Hello')\n",
            stderr="",
            returncode=0,
        )

        result = _grep_func(mock_runtime, pattern="def|print", output_mode="content", n=True)

        assert "1:def hello():" in result
        assert "2:    print('Hello')" in result

    @patch("subprocess.run")
    def test_count_mode(self, mock_run: MagicMock, mock_runtime: MagicMock) -> None:
        """Test count mode returns match counts."""
        mock_run.return_value = MagicMock(
            stdout="src/main.py:5\n",
            stderr="",
            returncode=0,
        )

        result = _grep_func(mock_runtime, pattern="TODO", output_mode="count")

        assert "src/main.py:5" in result


# =============================================================================
# Context Lines Tests
# =============================================================================


class TestGrepContext:
    """Tests for context line options."""

    @patch("subprocess.run")
    def test_context_both_sides(self, mock_run: MagicMock, mock_runtime: MagicMock) -> None:
        """Test C flag shows context on both sides."""
        mock_run.return_value = MagicMock(
            stdout="2-Line 2\n3-Line 3\n4-Line 4\n",
            stderr="",
            returncode=0,
        )

        _grep_func(mock_runtime, pattern="Line 3", output_mode="content", C=1)

        call_args = mock_run.call_args
        assert "-C" in call_args[0][0]
        assert "1" in call_args[0][0]

    @patch("subprocess.run")
    def test_context_before_after(self, mock_run: MagicMock, mock_runtime: MagicMock) -> None:
        """Test B and A flags separately."""
        mock_run.return_value = MagicMock(
            stdout="2-Line 2\n3-Line 3\n4-Line 4\n",
            stderr="",
            returncode=0,
        )

        _grep_func(mock_runtime, pattern="Line 3", output_mode="content", B=2, A=3)

        call_args = mock_run.call_args
        args = call_args[0][0]
        assert "-B" in args
        assert "-A" in args
        assert "2" in args[args.index("-B") + 1]
        assert "3" in args[args.index("-A") + 1]

    @patch("subprocess.run")
    def test_context_before_only(self, mock_run: MagicMock, mock_runtime: MagicMock) -> None:
        """Test only B flag without A."""
        mock_run.return_value = MagicMock(
            stdout="2-Line 2\n3-Line 3\n",
            stderr="",
            returncode=0,
        )

        _grep_func(mock_runtime, pattern="Line 3", output_mode="content", B=1)

        call_args = mock_run.call_args
        args = call_args[0][0]
        assert "-B" in args
        assert "1" in args[args.index("-B") + 1]
        assert "-A" not in args

    @patch("subprocess.run")
    def test_context_c_overrides_ba(self, mock_run: MagicMock, mock_runtime: MagicMock) -> None:
        """Test that C takes priority over B/A."""
        mock_run.return_value = MagicMock(stdout="", stderr="", returncode=0)

        _grep_func(mock_runtime, pattern="test", output_mode="content", B=2, A=3, C=1)

        call_args = mock_run.call_args
        args = call_args[0][0]
        # C should be present, B and A should NOT
        assert "-C" in args
        assert "-B" not in args
        assert "-A" not in args


# =============================================================================
# Edge Cases and Error Handling
# =============================================================================


class TestGrepEdgeCases:
    """Tests for edge cases and error handling."""

    @patch("subprocess.run")
    def test_no_matches_found(self, mock_run: MagicMock, mock_runtime: MagicMock) -> None:
        """Test returncode=1 (no matches) returns appropriate message."""
        mock_run.return_value = MagicMock(stdout="", stderr="", returncode=1)

        result = _grep_func(mock_runtime, pattern="nonexistent_pattern_xyz")

        assert "No matches found" in result

    @patch("subprocess.run")
    def test_ripgrep_error(self, mock_run: MagicMock, mock_runtime: MagicMock) -> None:
        """Test returncode=2 (rg error) returns error message."""
        mock_run.return_value = MagicMock(
            stdout="", stderr="error: invalid pattern", returncode=2
        )

        result = _grep_func(mock_runtime, pattern="[invalid")

        assert "Error executing ripgrep" in result
        assert "invalid pattern" in result

    @patch("subprocess.run")
    def test_unexpected_exception(self, mock_run: MagicMock, mock_runtime: MagicMock) -> None:
        """Test unexpected exception handling."""
        mock_run.side_effect = Exception("Something went wrong")

        result = _grep_func(mock_runtime, pattern="test")

        assert "Unexpected error" in result
        assert "Something went wrong" in result

    @patch("subprocess.run")
    def test_empty_output_no_error(self, mock_run: MagicMock, mock_runtime: MagicMock) -> None:
        """Test empty output with returncode=0."""
        mock_run.return_value = MagicMock(stdout="", stderr="", returncode=0)

        result = _grep_func(mock_runtime, pattern="test")

        assert "Search completed but no output" in result


# =============================================================================
# Filtering Options
# =============================================================================


class TestGrepFiltering:
    """Tests for file filtering options."""

    @patch("subprocess.run")
    def test_file_type_filter(self, mock_run: MagicMock, mock_runtime: MagicMock) -> None:
        """Test --type filter."""
        mock_run.return_value = MagicMock(
            stdout="src/main.py\n", stderr="", returncode=0
        )

        _grep_func(mock_runtime, pattern="class", type="py")

        call_args = mock_run.call_args
        args = call_args[0][0]
        assert "--type" in args
        assert "py" in args[args.index("--type") + 1]

    @patch("subprocess.run")
    def test_glob_filter(self, mock_run: MagicMock, mock_runtime: MagicMock) -> None:
        """Test --glob filter."""
        mock_run.return_value = MagicMock(
            stdout="src/App.tsx\n", stderr="", returncode=0
        )

        _grep_func(mock_runtime, pattern="useEffect", glob="*.{ts,tsx}")

        call_args = mock_run.call_args
        args = call_args[0][0]
        assert "--glob" in args
        assert "*.{ts,tsx}" in args


# =============================================================================
# Case Insensitivity
# =============================================================================


class TestGrepCaseInsensitive:
    """Tests for case insensitive search."""

    @patch("subprocess.run")
    def test_case_insensitive(self, mock_run: MagicMock, mock_runtime: MagicMock) -> None:
        """Test -i flag for case insensitive search."""
        mock_run.return_value = MagicMock(
            stdout="src/ErrorHandler.py\n", stderr="", returncode=0
        )

        _grep_func(mock_runtime, pattern="error", i=True)

        call_args = mock_run.call_args
        assert "-i" in call_args[0][0]

    @patch("subprocess.run")
    def test_case_sensitive_default(self, mock_run: MagicMock, mock_runtime: MagicMock) -> None:
        """Test default is case sensitive (no -i flag)."""
        mock_run.return_value = MagicMock(
            stdout="", stderr="", returncode=1
        )

        _grep_func(mock_runtime, pattern="Error")

        call_args = mock_run.call_args
        assert "-i" not in call_args[0][0]


# =============================================================================
# Pagination (head_limit & offset)
# =============================================================================


class TestGrepPagination:
    """Tests for head_limit and offset."""

    @patch("subprocess.run")
    def test_head_limit(self, mock_run: MagicMock, mock_runtime: MagicMock) -> None:
        """Test head_limit restricts output lines."""
        lines = "\n".join([f"file{i}.py" for i in range(200)])
        mock_run.return_value = MagicMock(
            stdout=lines, stderr="", returncode=0
        )

        result = _grep_func(mock_runtime, pattern="test", head_limit=50)

        # Only first 50 lines should be returned
        assert "file0.py" in result
        assert "file49.py" in result
        assert "file50.py" not in result

    @patch("subprocess.run")
    def test_offset_and_head_limit(self, mock_run: MagicMock, mock_runtime: MagicMock) -> None:
        """Test offset skips lines before head_limit."""
        lines = "\n".join([f"file{i}.py" for i in range(100)])
        mock_run.return_value = MagicMock(
            stdout=lines, stderr="", returncode=0
        )

        result = _grep_func(mock_runtime, pattern="test", offset=20, head_limit=10)

        # Should contain lines 20-29
        assert "file20.py" in result
        assert "file29.py" in result
        assert "file19.py" not in result
        assert "file30.py" not in result


# =============================================================================
# Multiline Mode
# =============================================================================


class TestGrepMultiline:
    """Tests for multiline mode."""

    @patch("subprocess.run")
    def test_multiline_flag(self, mock_run: MagicMock, mock_runtime: MagicMock) -> None:
        """Test -U and --multiline-dotall flags."""
        mock_run.return_value = MagicMock(
            stdout="def foo():\n    pass\n", stderr="", returncode=0
        )

        _grep_func(mock_runtime, pattern="def \\w+\\([\\s\\S]*?return", multiline=True)

        call_args = mock_run.call_args
        args = call_args[0][0]
        assert "-U" in args
        assert "--multiline-dotall" in args

    @patch("subprocess.run")
    def test_multiline_off_by_default(self, mock_run: MagicMock, mock_runtime: MagicMock) -> None:
        """Test multiline is off by default."""
        mock_run.return_value = MagicMock(
            stdout="", stderr="", returncode=1
        )

        _grep_func(mock_runtime, pattern="def test")

        call_args = mock_run.call_args
        assert "-U" not in call_args[0][0]


# =============================================================================
# Ignore Patterns
# =============================================================================


class TestGrepIgnorePatterns:
    """Tests for default ignore patterns."""

    @patch("subprocess.run")
    def test_default_ignore_patterns_applied(self, mock_run: MagicMock, mock_runtime: MagicMock) -> None:
        """Test DEFAULT_IGNORE_PATTERNS are passed as negated globs."""
        mock_run.return_value = MagicMock(
            stdout="src/main.py\n", stderr="", returncode=0
        )

        _grep_func(mock_runtime, pattern="test")
        call_args = mock_run.call_args
        args = call_args[0][0]
        # Verify some common ignore patterns
        assert "!node_modules/**" in args
        assert "!__pycache__/**" in args
        assert "!.git/**" in args
        assert "!.venv/**" in args

    @patch("subprocess.run")
    def test_user_glob_plus_default_ignores(self, mock_run: MagicMock, mock_runtime: MagicMock) -> None:
        """Test user glob works alongside default ignores."""
        mock_run.return_value = MagicMock(
            stdout="src/App.tsx\n", stderr="", returncode=0
        )

        _grep_func(mock_runtime, pattern="useEffect", glob="*.tsx")

        call_args = mock_run.call_args
        args = call_args[0][0]
        # User glob should be present
        assert "--glob" in args
        assert "*.tsx" in args
        # Default ignores should also be present
        assert "!.git/**" in args


# =============================================================================
# Reminders
# =============================================================================


class TestGrepReminders:
    """Tests for TODO reminders in output."""

    @patch("subprocess.run")
    def test_reminder_included_when_todos_pending(
        self, mock_run: MagicMock, mock_runtime_with_todos: MagicMock
    ) -> None:
        """Test reminder is appended when there are pending todos."""
        mock_run.return_value = MagicMock(
            stdout="src/main.py\n", stderr="", returncode=0
        )

        result = _grep_func(mock_runtime_with_todos, pattern="test")

        assert "TODO STATUS" in result
        assert "Fix bug" in result

    @patch("subprocess.run")
    def test_no_reminder_when_no_todos(
        self, mock_run: MagicMock, mock_runtime: MagicMock
    ) -> None:
        """Test no reminder when todos list is empty."""
        mock_run.return_value = MagicMock(
            stdout="src/main.py\n", stderr="", returncode=0
        )

        result = _grep_func(mock_runtime, pattern="test")

        assert "TODO STATUS" not in result

# =============================================================================
# Command Construction
# =============================================================================


class TestGrepCommandConstruction:
    """Tests for correct ripgrep command line construction."""

    @patch("subprocess.run")
    def test_default_search_path_is_dot(self, mock_run: MagicMock, mock_runtime: MagicMock) -> None:
        """Test default search path is '.' when path is None."""
        mock_run.return_value = MagicMock(
            stdout="src/main.py\n", stderr="", returncode=0
        )

        _grep_func(mock_runtime, pattern="test")
        call_args = mock_run.call_args
        args = call_args[0][0]
        # The last argument should be the search path
        assert args[-1] == "."

    @patch("subprocess.run")
    def test_custom_search_path(self, mock_run: MagicMock, mock_runtime: MagicMock) -> None:
        """Test custom search path is used."""
        mock_run.return_value = MagicMock(
            stdout="src/main.py\n", stderr="", returncode=0
        )

        _grep_func(mock_runtime, pattern="test", path="/custom/path")

        call_args = mock_run.call_args
        args = call_args[0][0]
        assert args[-1] == "/custom/path"

    @patch("subprocess.run")
    def test_pattern_position(self, mock_run: MagicMock, mock_runtime: MagicMock) -> None:
        """Test pattern is the second-to-last argument."""
        mock_run.return_value = MagicMock(
            stdout="src/main.py\n", stderr="", returncode=0
        )

        _grep_func(mock_runtime, pattern="my_pattern")

        call_args = mock_run.call_args
        args = call_args[0][0]
        # Pattern should be before the search path
        pattern_idx = next(i for i, a in enumerate(args) if a == "my_pattern")
        assert pattern_idx == len(args) - 2

    @patch("subprocess.run")
    def test_encoding_and_error_handling(self, mock_run: MagicMock, mock_runtime: MagicMock) -> None:
        """Test subprocess encoding and error handling params."""
        mock_run.return_value = MagicMock(
            stdout="src/main.py\n", stderr="", returncode=0
        )

        _grep_func(mock_runtime, pattern="test")
        call_args = mock_run.call_args
        kwargs = call_args[1]
        assert kwargs["encoding"] == "utf-8"
        assert kwargs["errors"] == "replace"
        assert kwargs["capture_output"] is True
        assert kwargs["text"] is True
        assert kwargs["check"] is False

    @patch("subprocess.run")
    def test_all_flags_combined(self, mock_run: MagicMock, mock_runtime: MagicMock) -> None:
        """Test multiple flags can be combined."""
        mock_run.return_value = MagicMock(
            stdout="1:def test():\n2:    pass\n",
            stderr="",
            returncode=0,
        )

        _grep_func(
            mock_runtime,
            pattern="def test",
            path="/project/src",
            output_mode="content",
            C=2,
            n=True,
            i=True,
            glob="*.py",
        )

        call_args = mock_run.call_args
        args = call_args[0][0]

        assert args[-1] == "/project/src"
        assert "-C" in args
        assert "2" in args[args.index("-C") + 1]
        assert "-n" in args
        assert "-i" in args
        assert "--glob" in args
        assert "*.py" in args
        assert "def test" in args
