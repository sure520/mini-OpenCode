"""Cross-platform terminal for executing shell commands.

This module provides a unified terminal interface that works on:
- Windows (PowerShell/CMD)
- Linux (Bash)
- macOS (Bash/Zsh)

Uses subprocess for cross-platform compatibility instead of pexpect.
"""

import os
import subprocess
import sys
from typing import Optional


class CrossPlatformTerminal:
    """A cross-platform terminal for executing shell commands."""

    def __init__(self, cwd: Optional[str] = None, shell: Optional[str] = None):
        """
        Initialize CrossPlatformTerminal

        Args:
            cwd: Initial working directory, defaults to current directory
            shell: Shell to use (e.g., 'powershell', 'bash', 'cmd').
                   Auto-detects if None.
        """
        self.cwd = cwd or os.getcwd()
        
        # Auto-detect shell based on platform
        if shell is None:
            if sys.platform == "win32":
                # Prefer PowerShell on Windows
                self.shell = "powershell"
            else:
                # Use bash on Unix-like systems
                self.shell = "/bin/bash"
        else:
            self.shell = shell

    def execute(self, command: str, timeout: int = 60) -> str:
        """
        Execute shell command and return output

        Args:
            command: Command to execute
            timeout: Command execution timeout (seconds)

        Returns:
            Command output result (string)
        """
        if not command.strip():
            return ""

        try:
            # Execute command using subprocess
            # On Windows with shell=True, we need to pass the shell as the first argument
            if sys.platform == "win32" and self.shell:
                # For Windows, use PowerShell explicitly
                result = subprocess.run(
                    [self.shell, "-Command", command],
                    cwd=self.cwd,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=timeout,
                )
            else:
                # For Unix-like systems, use shell=True with executable
                result = subprocess.run(
                    command,
                    shell=True,
                    executable=self.shell,
                    cwd=self.cwd,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=timeout,
                )

            # Combine stdout and stderr
            output = result.stdout
            if result.stderr:
                if output:
                    output += "\n" + result.stderr
                else:
                    output = result.stderr

            return output.strip()

        except subprocess.TimeoutExpired:
            return f"Error: Command timed out after {timeout} seconds"
        except Exception as e:
            return f"Error executing command: {str(e)}"

    def getcwd(self) -> str:
        """
        Get current working directory

        Returns:
            Absolute path of current working directory
        """
        return self.cwd

    def setcwd(self, path: str) -> None:
        """
        Set current working directory

        Args:
            path: New working directory path
        """
        if os.path.isdir(path):
            self.cwd = path
        else:
            raise ValueError(f"Directory not found: {path}")

    def close(self) -> None:
        """Close terminal session (no-op for subprocess-based terminal)"""
        pass

    def __del__(self) -> None:
        """Destructor"""
        self.close()

    def __enter__(self):
        """Support with statement"""
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        """Support with statement"""
        self.close()
