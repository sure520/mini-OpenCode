"""Windows fallback implementation of SharedShell.

Windows lacks a POSIX-style PTY, so this implementation:
- Runs each command via subprocess.run on PowerShell
- Tracks `cwd` and environment additions in memory so multi-command
  sequences (e.g. `cd src; pwd`) appear persistent to both the user
  and the agent
- Buffers user keystrokes line-by-line; pressing Enter executes the
  buffered line through execute()
"""

from __future__ import annotations

import asyncio
import os
import re
import subprocess
from typing import TYPE_CHECKING

from mini_opencode.project import project

if TYPE_CHECKING:
    from .base import OutputListener


_CD_PATTERN = re.compile(
    r"""^\s*(?:cd|Set-Location|sl)\s+["']?([^"']+?)["']?\s*$""",
    re.IGNORECASE,
)
_ENV_PATTERN = re.compile(
    r"""^\s*\$env:([A-Za-z_][A-Za-z0-9_]*)\s*=\s*["']?([^"']*?)["']?\s*$""",
)
_SET_PATTERN = re.compile(
    r"""^\s*set\s+([A-Za-z_][A-Za-z0-9_]*)=(.*)$""",
    re.IGNORECASE,
)


class WindowsShell:
    """Logical persistent shell for Windows.

    Not a real PTY: interactive programs (vim, htop) are not supported.
    cd / Set-Location / $env:KEY=VAL are intercepted and tracked locally so
    subsequent commands see the updated state.
    """

    def __init__(self) -> None:
        self._cwd: str = str(project.root_dir)
        self._env: dict[str, str] = os.environ.copy()
        self._listeners: list[OutputListener] = []
        self._exec_lock = asyncio.Lock()
        self._started = False
        self._line_buffer: str = ""
        self._shell_exe = "powershell"
        self._announced = False

    @property
    def cwd(self) -> str:
        return self._cwd

    @property
    def shell_name(self) -> str:
        return self._shell_exe

    async def start(self) -> None:
        if self._started:
            return
        self._started = True
        if not self._announced:
            self._broadcast(
                f"[shell: {self._shell_exe}, mode: line-buffered, "
                "interactive programs not supported]\n"
            )
            self._broadcast(f"{self._cwd}> ")
            self._announced = True

    async def write_input(self, data: str) -> None:
        """Append keystrokes; flush a line on Enter."""
        if not self._started:
            await self.start()
        for ch in data:
            if ch in ("\r", "\n"):
                line = self._line_buffer
                self._line_buffer = ""
                self._broadcast("\n")
                if line.strip():
                    output, _ = await self.execute(line, timeout=60)
                    if output:
                        self._broadcast(output + "\n")
                self._broadcast(f"{self._cwd}> ")
            elif ch == "\x7f" or ch == "\b":
                if self._line_buffer:
                    self._line_buffer = self._line_buffer[:-1]
                    self._broadcast("\b \b")
            else:
                self._line_buffer += ch
                self._broadcast(ch)

    async def execute(
        self, command: str, timeout: int = 60
    ) -> tuple[str, int]:
        async with self._exec_lock:
            if not self._started:
                await self.start()

            stripped = command.strip()
            if not stripped:
                return "", 0

            # Intercept state-changing commands so we can track cwd/env
            # without spawning a process per command.
            cd_match = _CD_PATTERN.match(stripped)
            if cd_match:
                target = cd_match.group(1).strip()
                return self._handle_cd(target)

            env_match = _ENV_PATTERN.match(stripped)
            if env_match:
                key, value = env_match.group(1), env_match.group(2)
                self._env[key] = value
                return "", 0

            set_match = _SET_PATTERN.match(stripped)
            if set_match:
                key, value = set_match.group(1), set_match.group(2).strip()
                self._env[key] = value
                return "", 0

            return await self._run_subprocess(stripped, timeout)

    def _handle_cd(self, target: str) -> tuple[str, int]:
        if target in ("", "~"):
            new_path = os.path.expanduser("~")
        elif os.path.isabs(target):
            new_path = target
        else:
            new_path = os.path.normpath(os.path.join(self._cwd, target))
        if not os.path.isdir(new_path):
            err = f"cd: no such directory: {target}"
            return err, 1
        self._cwd = new_path
        return "", 0

    async def _run_subprocess(
        self, command: str, timeout: int
    ) -> tuple[str, int]:
        loop = asyncio.get_running_loop()

        def _run() -> tuple[str, int]:
            try:
                proc = subprocess.run(
                    [self._shell_exe, "-NoProfile", "-Command", command],
                    cwd=self._cwd,
                    env=self._env,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=timeout,
                )
            except subprocess.TimeoutExpired:
                return (
                    f"Error: Command timed out after {timeout} seconds",
                    -1,
                )
            except FileNotFoundError:
                return (
                    f"Error: shell executable not found: {self._shell_exe}",
                    127,
                )
            output = proc.stdout or ""
            if proc.stderr:
                output = output + ("\n" if output else "") + proc.stderr
            return output.strip(), proc.returncode

        output, code = await loop.run_in_executor(None, _run)
        if output:
            self._broadcast(output + "\n")
        return output, code

    def add_output_listener(self, listener: OutputListener) -> None:
        if listener not in self._listeners:
            self._listeners.append(listener)

    def remove_output_listener(self, listener: OutputListener) -> None:
        try:
            self._listeners.remove(listener)
        except ValueError:
            pass

    def _broadcast(self, text: str) -> None:
        for cb in list(self._listeners):
            try:
                cb(text)
            except Exception:
                pass

    async def close(self) -> None:
        self._started = False
        self._listeners.clear()
        self._line_buffer = ""

    def __repr__(self) -> str:  # pragma: no cover - trivial
        return (
            f"WindowsShell(shell={self._shell_exe!r}, "
            f"started={self._started}, cwd={self._cwd!r})"
        )
