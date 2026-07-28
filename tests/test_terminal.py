"""Unit tests for CrossPlatformTerminal.

Tests cover:
- Initialization and platform detection
- Command execution
- Error handling (timeout, exceptions)
- Working directory management
- Context manager support
- Cross-platform compatibility
"""

import os
import subprocess
import sys
from unittest.mock import MagicMock, patch

import pytest

from mini_opencode.tools.terminal.terminal import CrossPlatformTerminal


# =============================================================================
# Initialization Tests
# =============================================================================


class TestCrossPlatformTerminalInit:
    """Tests for CrossPlatformTerminal initialization."""

    def test_init_with_default_cwd(self) -> None:
        """Test initialization with default working directory."""
        terminal = CrossPlatformTerminal()

        assert terminal.cwd == os.getcwd()
        
        # Check shell auto-detection
        if sys.platform == "win32":
            assert terminal.shell == "powershell"
        else:
            assert terminal.shell == "/bin/bash"

    def test_init_with_custom_cwd(self) -> None:
        """Test initialization with custom working directory."""
        custom_cwd = "/tmp" if sys.platform != "win32" else "C:\\Temp"
        
        # Only test if directory exists
        if os.path.isdir(custom_cwd):
            terminal = CrossPlatformTerminal(cwd=custom_cwd)
            assert terminal.cwd == custom_cwd

    def test_init_with_custom_shell(self) -> None:
        """Test initialization with custom shell."""
        terminal = CrossPlatformTerminal(shell="zsh")
        assert terminal.shell == "zsh"

    def test_init_windows_powershell(self) -> None:
        """Test Windows auto-detects PowerShell."""
        with patch.object(sys, 'platform', 'win32'):
            terminal = CrossPlatformTerminal()
            assert terminal.shell == "powershell"

    def test_init_linux_bash(self) -> None:
        """Test Linux auto-detects bash."""
        with patch.object(sys, 'platform', 'linux'):
            terminal = CrossPlatformTerminal()
            assert terminal.shell == "/bin/bash"

    def test_init_macos_bash(self) -> None:
        """Test macOS auto-detects bash."""
        with patch.object(sys, 'platform', 'darwin'):
            terminal = CrossPlatformTerminal()
            assert terminal.shell == "/bin/bash"


# =============================================================================
# Command Execution Tests
# =============================================================================


class TestCrossPlatformTerminalExecute:
    """Tests for command execution."""

    @patch("subprocess.run")
    def test_execute_simple_command(self, mock_run: MagicMock) -> None:
        """Test executing a simple command."""
        mock_run.return_value = MagicMock(
            stdout="Hello, World!",
            stderr="",
            returncode=0
        )

        terminal = CrossPlatformTerminal()
        result = terminal.execute("echo 'Hello, World!'")

        # Verify subprocess.run was called correctly
        mock_run.assert_called_once()
        call_args = mock_run.call_args
        
        # Check command format based on platform
        if sys.platform == "win32":
            # Windows uses list format: [shell, -Command, command]
            assert call_args[0][0] == ["powershell", "-Command", "echo 'Hello, World!'"]
        else:
            # Unix uses string format with shell=True
            assert call_args[0][0] == "echo 'Hello, World!'"
        
        assert call_args[1]["capture_output"] is True
        assert call_args[1]["text"] is True
        
        assert result == "Hello, World!"

    @patch("subprocess.run")
    def test_execute_empty_command(self, mock_run: MagicMock) -> None:
        """Test executing empty command returns empty string."""
        terminal = CrossPlatformTerminal()
        result = terminal.execute("")

        assert result == ""
        mock_run.assert_not_called()

    @patch("subprocess.run")
    def test_execute_whitespace_command(self, mock_run: MagicMock) -> None:
        """Test executing whitespace-only command returns empty string."""
        terminal = CrossPlatformTerminal()
        result = terminal.execute("   \n  ")

        assert result == ""
        mock_run.assert_not_called()

    @patch("subprocess.run")
    def test_execute_with_stderr(self, mock_run: MagicMock) -> None:
        """Test command with both stdout and stderr."""
        mock_run.return_value = MagicMock(
            stdout="Output",
            stderr="Warning message",
            returncode=0
        )

        terminal = CrossPlatformTerminal()
        result = terminal.execute("some_command")

        assert "Output" in result
        assert "Warning message" in result

    @patch("subprocess.run")
    def test_execute_stderr_only(self, mock_run: MagicMock) -> None:
        """Test command with only stderr."""
        mock_run.return_value = MagicMock(
            stdout="",
            stderr="Error message",
            returncode=1
        )

        terminal = CrossPlatformTerminal()
        result = terminal.execute("some_command")

        assert result == "Error message"

    @patch("subprocess.run")
    def test_execute_with_cwd(self, mock_run: MagicMock) -> None:
        """Test command execution with custom working directory."""
        mock_run.return_value = MagicMock(
            stdout="Output",
            stderr="",
            returncode=0
        )

        terminal = CrossPlatformTerminal(cwd="/tmp")
        terminal.execute("pwd")

        call_args = mock_run.call_args
        assert call_args[1]["cwd"] == "/tmp"


# =============================================================================
# Error Handling Tests
# =============================================================================


class TestCrossPlatformTerminalErrors:
    """Tests for error handling."""

    @patch("subprocess.run")
    def test_execute_timeout(self, mock_run: MagicMock) -> None:
        """Test command timeout handling."""
        mock_run.side_effect = subprocess.TimeoutExpired("echo test", 5)

        terminal = CrossPlatformTerminal()
        result = terminal.execute("echo test", timeout=5)

        assert "Error: Command timed out" in result
        assert "5 seconds" in result

    @patch("subprocess.run")
    def test_execute_exception(self, mock_run: MagicMock) -> None:
        """Test generic exception handling."""
        mock_run.side_effect = Exception("Some error")

        terminal = CrossPlatformTerminal()
        result = terminal.execute("echo test")

        assert "Error executing command" in result
        assert "Some error" in result


# =============================================================================
# Working Directory Tests
# =============================================================================


class TestCrossPlatformTerminalCwd:
    """Tests for working directory management."""

    def test_getcwd(self) -> None:
        """Test getting current working directory."""
        terminal = CrossPlatformTerminal(cwd="/tmp")
        assert terminal.getcwd() == "/tmp"

    def test_setcwd_valid_directory(self) -> None:
        """Test setting valid working directory."""
        terminal = CrossPlatformTerminal()
        
        # Use a directory that exists on both Windows and Unix
        test_dir = os.path.dirname(os.getcwd())
        terminal.setcwd(test_dir)
        
        assert terminal.cwd == test_dir

    def test_setcwd_invalid_directory(self) -> None:
        """Test setting invalid working directory raises error."""
        terminal = CrossPlatformTerminal()
        
        with pytest.raises(ValueError, match="Directory not found"):
            terminal.setcwd("/nonexistent/path")


# =============================================================================
# Cleanup and Resource Management Tests
# =============================================================================


class TestCrossPlatformTerminalCleanup:
    """Tests for cleanup and resource management."""

    def test_close_noop(self) -> None:
        """Test close is a no-op for subprocess terminal."""
        terminal = CrossPlatformTerminal()
        
        # Should not raise
        terminal.close()

    def test_del_calls_close(self) -> None:
        """Test that __del__ calls close."""
        terminal = CrossPlatformTerminal()
        
        with patch.object(terminal, 'close') as mock_close:
            terminal.__del__()
            mock_close.assert_called_once()

    def test_del_safe_when_partial_init(self) -> None:
        """Test that __del__ is safe even with partial initialization."""
        # Simulate partial initialization
        terminal = CrossPlatformTerminal.__new__(CrossPlatformTerminal)
        
        # Should not raise any exception
        terminal.__del__()


# =============================================================================
# Context Manager Tests
# =============================================================================


class TestCrossPlatformTerminalContextManager:
    """Tests for context manager (with statement) support."""

    def test_enter_returns_self(self) -> None:
        """Test that __enter__ returns self."""
        terminal = CrossPlatformTerminal()
        
        with terminal as t:
            assert t is terminal

    def test_exit_calls_close(self) -> None:
        """Test that __exit__ calls close."""
        terminal = CrossPlatformTerminal()
        
        with patch.object(terminal, 'close') as mock_close:
            with terminal:
                pass
            mock_close.assert_called_once()

    def test_context_manager_closes_on_exception(self) -> None:
        """Test that context manager closes even when exception occurs."""
        terminal = CrossPlatformTerminal()
        
        with patch.object(terminal, 'close') as mock_close:
            with pytest.raises(ValueError):
                with terminal:
                    raise ValueError("Test exception")
            mock_close.assert_called_once()

    def test_with_statement_integration(self) -> None:
        """Test full with statement integration."""
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = MagicMock(
                stdout="Test Output",
                stderr="",
                returncode=0
            )
            
            with CrossPlatformTerminal() as terminal:
                result = terminal.execute("echo test")
                assert result == "Test Output"


# =============================================================================
# Platform-Specific Tests
# =============================================================================


class TestPlatformSpecific:
    """Tests for platform-specific behavior."""

    @patch("subprocess.run")
    def test_windows_executable_none(self, mock_run: MagicMock) -> None:
        """Test Windows uses list format with PowerShell."""
        mock_run.return_value = MagicMock(
            stdout="Output",
            stderr="",
            returncode=0
        )

        with patch.object(sys, 'platform', 'win32'):
            terminal = CrossPlatformTerminal(shell="powershell")
            terminal.execute("Write-Output 'test'")

            call_args = mock_run.call_args
            # On Windows, should use list format: [powershell, -Command, command]
            assert call_args[0][0] == ["powershell", "-Command", "Write-Output 'test'"]

    @patch("subprocess.run")
    def test_unix_executable_set(self, mock_run: MagicMock) -> None:
        """Test Unix-like systems pass executable to subprocess."""
        mock_run.return_value = MagicMock(
            stdout="Output",
            stderr="",
            returncode=0
        )

        with patch.object(sys, 'platform', 'linux'):
            terminal = CrossPlatformTerminal()
            terminal.execute("echo test")

            call_args = mock_run.call_args
            # On Unix, should use string format with shell=True
            assert call_args[0][0] == "echo test"
            assert call_args[1].get("shell") is True
            assert call_args[1].get("executable") == "/bin/bash"


# =============================================================================
# Integration-like Tests
# =============================================================================


class TestIntegration:
    """Integration-like tests with more realistic scenarios."""

    @patch("subprocess.run")
    def test_sequential_commands(self, mock_run: MagicMock) -> None:
        """Test executing multiple commands in sequence."""
        mock_run.return_value = MagicMock(
            stdout="Output",
            stderr="",
            returncode=0
        )

        terminal = CrossPlatformTerminal()
        
        result1 = terminal.execute("echo first")
        result2 = terminal.execute("echo second")
        result3 = terminal.execute("echo third")

        # All should succeed
        assert result1 == "Output"
        assert result2 == "Output"
        assert result3 == "Output"
        
        # Should have called subprocess.run 3 times
        assert mock_run.call_count == 3

    @patch("subprocess.run")
    def test_command_with_custom_timeout(self, mock_run: MagicMock) -> None:
        """Test command with custom timeout."""
        mock_run.return_value = MagicMock(
            stdout="Output",
            stderr="",
            returncode=0
        )

        terminal = CrossPlatformTerminal()
        terminal.execute("sleep 10", timeout=30)

        call_args = mock_run.call_args
        assert call_args[1]["timeout"] == 30

    @patch("subprocess.run")
    def test_command_strips_output(self, mock_run: MagicMock) -> None:
        """Test that output is stripped of leading/trailing whitespace."""
        mock_run.return_value = MagicMock(
            stdout="\n\n  Output Content  \n\n",
            stderr="",
            returncode=0
        )

        terminal = CrossPlatformTerminal()
        result = terminal.execute("echo test")

        assert result == "Output Content"
