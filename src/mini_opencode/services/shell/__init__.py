"""Shared shell service.

Provides a single long-lived shell process shared by:
- The user's interactive terminal panel (TerminalView)
- The agent's bash tool

Cross-platform strategy:
- POSIX (Linux/macOS): real PTY via pty.openpty() + interactive bash
- Windows: subprocess fallback with logical cwd/env tracking
"""

from __future__ import annotations

import sys

from .base import SharedShellProtocol

_shared_shell: SharedShellProtocol | None = None


def get_shared_shell() -> SharedShellProtocol:
    """Return the singleton SharedShell for the current platform.

    Returns:
        The shared shell instance. Lazily created on first call.
    """
    global _shared_shell
    if _shared_shell is None:
        if sys.platform == "win32":
            from .windows_shell import WindowsShell

            _shared_shell = WindowsShell()
        else:
            from .posix_shell import PosixPtyShell

            _shared_shell = PosixPtyShell()
    return _shared_shell


async def reset_shared_shell() -> None:
    """Tear down the current shared shell (e.g. on app shutdown)."""
    global _shared_shell
    if _shared_shell is not None:
        await _shared_shell.close()
        _shared_shell = None


__all__ = ["SharedShellProtocol", "get_shared_shell", "reset_shared_shell"]
