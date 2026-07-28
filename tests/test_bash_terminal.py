"""Unit tests for BashTerminal.

Tests cover:
- Initialization and cleanup
- Command execution
- Output parsing and cleaning
- Error handling (timeout, EOF)
- Context manager support
- Destructor safety
- Working directory management
"""

import os
import sys
from unittest.mock import MagicMock, patch, call

import pytest

# Skip all tests if on Windows since pexpect.spawn is not available
pytestmark = pytest.mark.skipif(
    sys.platform == "win32",
    reason="pexpect.spawn is not available on Windows"
)

# Mock pexpect exceptions before importing BashTerminal
import pexpect
TIMEOUT = pexpect.TIMEOUT
EOF = pexpect.EOF

from mini_opencode.tools.terminal.bash_terminal import BashTerminal


# =============================================================================
# Initialization Tests
# =============================================================================


class TestBashTerminalInit:
    """Tests for BashTerminal initialization."""

    @patch("mini_opencode.tools.terminal.bash_terminal.pexpect.spawn")
    def test_init_with_default_cwd(self, mock_spawn: MagicMock) -> None:
        """Test initialization with default working directory."""
        mock_shell = MagicMock()
        mock_spawn.return_value = mock_shell

        terminal = BashTerminal()

        assert terminal.cwd == os.getcwd()
        mock_spawn.assert_called_once_with(
            "/bin/bash", encoding="utf-8", echo=False, searchwindowsize=1024 * 10
        )
        # Should set custom prompt
        assert mock_shell.sendline.call_count >= 2  # PS1 and PS2
        assert terminal.prompt.startswith("BASH_TERMINAL_PROMPT_")

    @patch("mini_opencode.tools.terminal.bash_terminal.pexpect.spawn")
    def test_init_with_custom_cwd(self, mock_spawn: MagicMock) -> None:
        """Test initialization with custom working directory."""
        mock_shell = MagicMock()
        mock_spawn.return_value = mock_shell

        custom_cwd = "/tmp/test_dir"
        terminal = BashTerminal(cwd=custom_cwd)

        assert terminal.cwd == custom_cwd
        # Should execute cd command
        mock_shell.sendline.assert_any_call(f'cd "{custom_cwd}"')

    @patch("mini_opencode.tools.terminal.bash_terminal.pexpect.spawn")
    def test_init_sets_custom_prompt(self, mock_spawn: MagicMock) -> None:
        """Test that custom prompt is set correctly."""
        mock_shell = MagicMock()
        mock_spawn.return_value = mock_shell

        terminal = BashTerminal()

        # Check PS1 is set
        ps1_call = None
        for call_args in mock_shell.sendline.call_args_list:
            if 'PS1=' in str(call_args):
                ps1_call = call_args[0][0]
                break
        
        assert ps1_call is not None
        assert terminal.prompt in ps1_call

    @patch("mini_opencode.tools.terminal.bash_terminal.pexpect.spawn")
    def test_init_sets_secondary_prompt(self, mock_spawn: MagicMock) -> None:
        """Test that secondary prompt (PS2) is set to empty."""
        mock_shell = MagicMock()
        mock_spawn.return_value = mock_shell

        BashTerminal()

        # Check PS2 is set to empty
        mock_shell.sendline.assert_any_call('PS2=""')

    @patch("mini_opencode.tools.terminal.bash_terminal.pexpect.spawn")
    def test_init_prompt_expect_calls(self, mock_spawn: MagicMock) -> None:
        """Test that initialization waits for prompt after setting."""
        mock_shell = MagicMock()
        mock_spawn.return_value = mock_shell

        BashTerminal()

        # Should expect prompt twice (after PS1 and PS2)
        assert mock_shell.expect.call_count >= 2


# =============================================================================
# Command Execution Tests
# =============================================================================


class TestBashTerminalExecute:
    """Tests for command execution."""

    @patch("mini_opencode.tools.terminal.bash_terminal.pexpect.spawn")
    def test_execute_simple_command(self, mock_spawn: MagicMock) -> None:
        """Test executing a simple command."""
        mock_shell = MagicMock()
        mock_spawn.return_value = mock_shell
        mock_shell.before = "Hello, World!"

        terminal = BashTerminal()
        result = terminal.execute("echo 'Hello, World!'")

        # Should send wrapped command
        wrapped_call = None
        for call_args in mock_shell.sendline.call_args_list:
            if "echo" in str(call_args):
                wrapped_call = call_args[0][0]
                break
        
        assert wrapped_call is not None
        assert "{\n" in wrapped_call
        assert "echo 'Hello, World!'" in wrapped_call
        assert "\n}" in wrapped_call

        # Should wait for prompt
        mock_shell.expect.assert_called()
        
        # Should return cleaned output
        assert result == "Hello, World!"

    @patch("mini_opencode.tools.terminal.bash_terminal.pexpect.spawn")
    def test_execute_empty_command(self, mock_spawn: MagicMock) -> None:
        """Test executing empty command returns empty string."""
        mock_shell = MagicMock()
        mock_spawn.return_value = mock_shell

        terminal = BashTerminal()
        result = terminal.execute("")

        assert result == ""
        mock_shell.sendline.assert_not_called()

    @patch("mini_opencode.tools.terminal.bash_terminal.pexpect.spawn")
    def test_execute_whitespace_command(self, mock_spawn: MagicMock) -> None:
        """Test executing whitespace-only command returns empty string."""
        mock_shell = MagicMock()
        mock_spawn.return_value = mock_shell

        terminal = BashTerminal()
        result = terminal.execute("   \n  ")

        assert result == ""

    @patch("mini_opencode.tools.terminal.bash_terminal.pexpect.spawn")
    def test_execute_removes_echoed_command(self, mock_spawn: MagicMock) -> None:
        """Test that echoed command is removed from output."""
        mock_shell = MagicMock()
        mock_spawn.return_value = mock_shell
        
        # Simulate output with echoed command
        command = "echo test"
        wrapped = "{\necho test\n}"
        mock_shell.before = f"{wrapped}\nTest Output"

        terminal = BashTerminal()
        result = terminal.execute(command)

        assert "echo test" not in result
        assert "Test Output" in result

    @patch("mini_opencode.tools.terminal.bash_terminal.pexpect.spawn")
    def test_execute_removes_ansi_escape_sequences(self, mock_spawn: MagicMock) -> None:
        """Test that ANSI escape sequences are removed."""
        mock_shell = MagicMock()
        mock_spawn.return_value = mock_shell
        
        # Output with ANSI color codes
        mock_shell.before = "\x1B[32mGreen Text\x1B[0m"

        terminal = BashTerminal()
        result = terminal.execute("echo test")

        assert "\x1B" not in result
        assert result == "Green Text"

    @patch("mini_opencode.tools.terminal.bash_terminal.pexpect.spawn")
    def test_execute_strips_leading_trailing_newlines(self, mock_spawn: MagicMock) -> None:
        """Test that leading and trailing newlines are stripped."""
        mock_shell = MagicMock()
        mock_spawn.return_value = mock_shell
        mock_shell.before = "\n\nOutput Content\n\n"

        terminal = BashTerminal()
        result = terminal.execute("echo test")

        assert result == "Output Content"


# =============================================================================
# Error Handling Tests
# =============================================================================


class TestBashTerminalErrors:
    """Tests for error handling."""

    @patch("mini_opencode.tools.terminal.bash_terminal.pexpect.spawn")
    def test_execute_timeout(self, mock_spawn: MagicMock) -> None:
        """Test command timeout handling."""
        mock_shell = MagicMock()
        mock_spawn.return_value = mock_shell
        mock_shell.expect.side_effect = TIMEOUT("Command timed out")
        mock_shell.before = "Partial output"

        terminal = BashTerminal()
        result = terminal.execute("sleep 100", timeout=1)

        assert "Error: Command timed out" in result
        assert "1 seconds" in result
        assert "Partial output" in result

    @patch("mini_opencode.tools.terminal.bash_terminal.pexpect.spawn")
    def test_execute_eof(self, mock_spawn: MagicMock) -> None:
        """Test unexpected EOF handling."""
        mock_shell = MagicMock()
        mock_spawn.return_value = mock_shell
        mock_shell.expect.side_effect = EOF("Session ended")
        mock_shell.before = "Some output before EOF"

        terminal = BashTerminal()
        result = terminal.execute("echo test")

        assert "Error: Terminal session ended unexpectedly" in result
        assert "Some output before EOF" in result

    @patch("mini_opencode.tools.terminal.bash_terminal.pexpect.spawn")
    def test_execute_custom_timeout(self, mock_spawn: MagicMock) -> None:
        """Test custom timeout value is passed to expect."""
        mock_shell = MagicMock()
        mock_spawn.return_value = mock_shell
        mock_shell.before = "Output"

        terminal = BashTerminal()
        terminal.execute("echo test", timeout=30)

        # Check that expect was called with timeout=30
        mock_shell.expect.assert_called()
        call_kwargs = mock_shell.expect.call_args
        assert call_kwargs[1]["timeout"] == 30


# =============================================================================
# Working Directory Tests
# =============================================================================


class TestBashTerminalCwd:
    """Tests for working directory management."""

    @patch("mini_opencode.tools.terminal.bash_terminal.pexpect.spawn")
    def test_getcwd(self, mock_spawn: MagicMock) -> None:
        """Test getting current working directory."""
        mock_shell = MagicMock()
        mock_spawn.return_value = mock_shell
        mock_shell.before = "/tmp/test_dir"

        terminal = BashTerminal()
        result = terminal.getcwd()

        # Should execute pwd command
        pwd_call = None
        for call_args in mock_shell.sendline.call_args_list:
            if "pwd" in str(call_args):
                pwd_call = call_args[0][0]
                break
        
        assert pwd_call is not None
        assert result == "/tmp/test_dir"

    @patch("mini_opencode.tools.terminal.bash_terminal.pexpect.spawn")
    def test_getcwd_strips_whitespace(self, mock_spawn: MagicMock) -> None:
        """Test that getcwd strips whitespace."""
        mock_shell = MagicMock()
        mock_spawn.return_value = mock_shell
        mock_shell.before = "/tmp/test_dir\n"

        terminal = BashTerminal()
        result = terminal.getcwd()

        assert result == "/tmp/test_dir"


# =============================================================================
# Cleanup and Resource Management Tests
# =============================================================================


class TestBashTerminalCleanup:
    """Tests for cleanup and resource management."""

    @patch("mini_opencode.tools.terminal.bash_terminal.pexpect.spawn")
    def test_close_alive_shell(self, mock_spawn: MagicMock) -> None:
        """Test closing an alive shell."""
        mock_shell = MagicMock()
        mock_shell.isalive.return_value = True
        mock_spawn.return_value = mock_shell

        terminal = BashTerminal()
        terminal.close()

        mock_shell.sendline.assert_called_with("exit")
        mock_shell.close.assert_called_once()

    @patch("mini_opencode.tools.terminal.bash_terminal.pexpect.spawn")
    def test_close_dead_shell(self, mock_spawn: MagicMock) -> None:
        """Test closing a dead shell."""
        mock_shell = MagicMock()
        mock_shell.isalive.return_value = False
        mock_spawn.return_value = mock_shell

        terminal = BashTerminal()
        terminal.close()

        mock_shell.sendline.assert_not_called()
        mock_shell.close.assert_not_called()

    @patch("pexpect.spawn")
    def test_close_without_shell_attribute(self, mock_spawn: MagicMock) -> None:
        """Test close when shell attribute doesn't exist (partial initialization)."""
        terminal = BashTerminal.__new__(BashTerminal)
        terminal.cwd = "/tmp"
        # Don't set shell attribute to simulate failed __init__
        
        # Should not raise AttributeError
        terminal.close()

    @patch("mini_opencode.tools.terminal.bash_terminal.pexpect.spawn")
    def test_del_calls_close(self, mock_spawn: MagicMock) -> None:
        """Test that __del__ calls close."""
        mock_shell = MagicMock()
        mock_shell.isalive.return_value = True
        mock_spawn.return_value = mock_shell

        terminal = BashTerminal()
        
        with patch.object(terminal, 'close') as mock_close:
            terminal.__del__()
            mock_close.assert_called_once()

    @patch("pexpect.spawn")
    def test_del_safe_when_init_failed(self) -> None:
        """Test that __del__ is safe even when __init__ failed."""
        # Simulate failed initialization
        terminal = BashTerminal.__new__(BashTerminal)
        terminal.cwd = "/tmp"
        # shell attribute not set
        
        # Should not raise any exception
        terminal.__del__()


# =============================================================================
# Context Manager Tests
# =============================================================================


class TestBashTerminalContextManager:
    """Tests for context manager (with statement) support."""

    @patch("mini_opencode.tools.terminal.bash_terminal.pexpect.spawn")
    def test_enter_returns_self(self, mock_spawn: MagicMock) -> None:
        """Test that __enter__ returns self."""
        mock_shell = MagicMock()
        mock_spawn.return_value = mock_shell

        terminal = BashTerminal()
        
        with terminal as t:
            assert t is terminal

    @patch("mini_opencode.tools.terminal.bash_terminal.pexpect.spawn")
    def test_exit_calls_close(self, mock_spawn: MagicMock) -> None:
        """Test that __exit__ calls close."""
        mock_shell = MagicMock()
        mock_shell.isalive.return_value = True
        mock_spawn.return_value = mock_shell

        terminal = BashTerminal()
        
        with patch.object(terminal, 'close') as mock_close:
            with terminal:
                pass
            mock_close.assert_called_once()

    @patch("mini_opencode.tools.terminal.bash_terminal.pexpect.spawn")
    def test_context_manager_closes_on_exception(self, mock_spawn: MagicMock) -> None:
        """Test that context manager closes even when exception occurs."""
        mock_shell = MagicMock()
        mock_shell.isalive.return_value = True
        mock_spawn.return_value = mock_shell

        terminal = BashTerminal()
        
        with patch.object(terminal, 'close') as mock_close:
            with pytest.raises(ValueError):
                with terminal:
                    raise ValueError("Test exception")
            mock_close.assert_called_once()

    @patch("mini_opencode.tools.terminal.bash_terminal.pexpect.spawn")
    def test_with_statement_integration(self, mock_spawn: MagicMock) -> None:
        """Test full with statement integration."""
        mock_shell = MagicMock()
        mock_shell.isalive.return_value = True
        mock_shell.before = "Test Output"
        mock_spawn.return_value = mock_shell

        with BashTerminal() as terminal:
            result = terminal.execute("echo test")
            assert result == "Test Output"
        
        # Shell should be closed after exiting context
        mock_shell.close.assert_called_once()


# =============================================================================
# Output Parsing Edge Cases
# =============================================================================


class TestOutputParsing:
    """Tests for output parsing edge cases."""

    @patch("mini_opencode.tools.terminal.bash_terminal.pexpect.spawn")
    def test_execute_multiline_output(self, mock_spawn: MagicMock) -> None:
        """Test handling multiline output."""
        mock_shell = MagicMock()
        mock_spawn.return_value = mock_shell
        mock_shell.before = "Line 1\nLine 2\nLine 3"

        terminal = BashTerminal()
        result = terminal.execute("echo test")

        assert result == "Line 1\nLine 2\nLine 3"

    @patch("mini_opencode.tools.terminal.bash_terminal.pexpect.spawn")
    def test_execute_preserves_internal_indentation(self, mock_spawn: MagicMock) -> None:
        """Test that internal indentation is preserved."""
        mock_shell = MagicMock()
        mock_spawn.return_value = mock_shell
        mock_shell.before = "    indented line\n        more indent"

        terminal = BashTerminal()
        result = terminal.execute("echo test")

        assert "    indented line" in result
        assert "        more indent" in result

    @patch("mini_opencode.tools.terminal.bash_terminal.pexpect.spawn")
    def test_execute_empty_output(self, mock_spawn: MagicMock) -> None:
        """Test handling empty output."""
        mock_shell = MagicMock()
        mock_spawn.return_value = mock_shell
        mock_shell.before = ""

        terminal = BashTerminal()
        result = terminal.execute("echo test")

        assert result == ""

    @patch("mini_opencode.tools.terminal.bash_terminal.pexpect.spawn")
    def test_execute_none_output(self, mock_spawn: MagicMock) -> None:
        """Test handling None output."""
        mock_shell = MagicMock()
        mock_spawn.return_value = mock_shell
        mock_shell.before = None

        terminal = BashTerminal()
        result = terminal.execute("echo test")

        assert result == ""

    @patch("mini_opencode.tools.terminal.bash_terminal.pexpect.spawn")
    def test_execute_complex_ansi_sequences(self, mock_spawn: MagicMock) -> None:
        """Test removal of complex ANSI escape sequences."""
        mock_shell = MagicMock()
        mock_spawn.return_value = mock_shell
        
        # Various ANSI sequences
        mock_shell.before = (
            "\x1B[1;31mBold Red\x1B[0m\n"
            "\x1B[2J\x1B[HClear Screen\n"
            "\x1B[?25lHide Cursor\x1B[?25hShow Cursor"
        )

        terminal = BashTerminal()
        result = terminal.execute("echo test")

        assert "\x1B" not in result
        assert "Bold Red" in result
        assert "Clear Screen" in result
        assert "Hide Cursor" in result
        assert "Show Cursor" in result


# =============================================================================
# Integration-like Tests (with mocking)
# =============================================================================


class TestIntegration:
    """Integration-like tests with more realistic scenarios."""

    @patch("mini_opencode.tools.terminal.bash_terminal.pexpect.spawn")
    def test_sequential_commands(self, mock_spawn: MagicMock) -> None:
        """Test executing multiple commands in sequence."""
        mock_shell = MagicMock()
        mock_shell.before = "Output"
        mock_spawn.return_value = mock_shell

        terminal = BashTerminal()
        
        result1 = terminal.execute("echo first")
        result2 = terminal.execute("echo second")
        result3 = terminal.execute("echo third")

        # All should succeed
        assert result1 == "Output"
        assert result2 == "Output"
        assert result3 == "Output"
        
        # Should have sent 3 commands
        sendline_calls = [c for c in mock_shell.sendline.call_args_list if "echo" in str(c)]
        assert len(sendline_calls) == 3

    @patch("mini_opencode.tools.terminal.bash_terminal.pexpect.spawn")
    def test_command_with_special_characters(self, mock_spawn: MagicMock) -> None:
        """Test command with special characters."""
        mock_shell = MagicMock()
        mock_spawn.return_value = mock_shell
        mock_shell.before = "Special: $HOME & < > | ;"

        terminal = BashTerminal()
        result = terminal.execute('echo "Special: $HOME & < > | ;"')

        assert "Special:" in result

    @patch("mini_opencode.tools.terminal.bash_terminal.pexpect.spawn")
    def test_command_output_with_numbers_and_symbols(self, mock_spawn: MagicMock) -> None:
        """Test output containing numbers and symbols."""
        mock_shell = MagicMock()
        mock_spawn.return_value = mock_shell
        mock_shell.before = "Result: 42 + 8 = 50 (100%)"

        terminal = BashTerminal()
        result = terminal.execute("calculate")

        assert "42" in result
        assert "100%" in result
