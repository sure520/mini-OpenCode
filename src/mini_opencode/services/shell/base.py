"""Protocol for the cross-platform shared shell."""

from __future__ import annotations

from typing import Callable, Protocol, runtime_checkable

OutputListener = Callable[[str], None]


@runtime_checkable
class SharedShellProtocol(Protocol):
    """Interface a shared shell implementation must satisfy."""

    async def start(self) -> None:
        """Start the underlying shell process.

        Idempotent: calling start() on an already-started shell is a no-op.
        """
        ...

    async def write_input(self, data: str) -> None:
        """Forward user keystrokes to the shell.

        Args:
            data: Raw characters typed by the user (may include control codes).
        """
        ...

    async def execute(self, command: str, timeout: int = 60) -> tuple[str, int]:
        """Run a single command and capture its output and exit code.

        Used by the agent's bash tool. Output is captured *and* still
        broadcast to listeners so the user sees what the agent does.

        Args:
            command: The command line to execute.
            timeout: Maximum seconds to wait before returning a timeout error.

        Returns:
            Tuple of (combined_output, exit_code). exit_code is -1 on timeout.
        """
        ...

    def add_output_listener(self, listener: OutputListener) -> None:
        """Register a callback that receives every chunk of shell output."""
        ...

    def remove_output_listener(self, listener: OutputListener) -> None:
        """Unregister a previously added listener."""
        ...

    @property
    def cwd(self) -> str:
        """Return the shell's current working directory."""
        ...

    @property
    def shell_name(self) -> str:
        """Return a human-readable name of the underlying shell (e.g. 'bash')."""
        ...

    async def close(self) -> None:
        """Terminate the shell process and release resources."""
        ...
