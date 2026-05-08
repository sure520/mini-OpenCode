"""POSIX implementation of SharedShell using a real PTY."""

from __future__ import annotations

import asyncio
import os
import re
import shutil
import uuid
from typing import TYPE_CHECKING

from mini_opencode.project import project

if TYPE_CHECKING:
    from .base import OutputListener

# These imports are only valid on POSIX. Importing them on Windows would
# crash at import time, so the factory in __init__.py never imports this
# module on win32.
import fcntl  # noqa: E402  POSIX only
import pty  # noqa: E402  POSIX only
import termios  # noqa: E402  POSIX only

_ANSI_ESCAPE = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]|\x1b\][^\x07]*\x07|\r")


class PosixPtyShell:
    """Long-lived bash process driven through a PTY pair."""

    def __init__(self) -> None:
        self._master_fd: int | None = None
        self._slave_fd: int | None = None
        self._proc: asyncio.subprocess.Process | None = None
        self._listeners: list[OutputListener] = []
        self._buffer: bytearray = bytearray()
        self._exec_lock = asyncio.Lock()
        self._started = False
        self._shell_path = shutil.which("bash") or "/bin/sh"
        self._cwd: str = str(project.root_dir)

    @property
    def cwd(self) -> str:
        return self._cwd

    @property
    def shell_name(self) -> str:
        return os.path.basename(self._shell_path)

    async def start(self) -> None:
        if self._started:
            return

        master, slave = pty.openpty()
        self._master_fd = master
        self._slave_fd = slave

        # Non-blocking master fd so add_reader can drain without blocking.
        flags = fcntl.fcntl(master, fcntl.F_GETFL)
        fcntl.fcntl(master, fcntl.F_SETFL, flags | os.O_NONBLOCK)

        # Disable echo on the slave side so we don't double-echo user input.
        try:
            attrs = termios.tcgetattr(slave)
            attrs[3] &= ~termios.ECHO  # lflag
            termios.tcsetattr(slave, termios.TCSANOW, attrs)
        except termios.error:
            pass

        env = os.environ.copy()
        env.setdefault("TERM", "xterm-256color")
        # Custom prompt makes parsing easier and avoids ANSI noise.
        env["PS1"] = r"\w$ "

        self._proc = await asyncio.create_subprocess_exec(
            self._shell_path,
            "-i",
            stdin=slave,
            stdout=slave,
            stderr=slave,
            env=env,
            cwd=self._cwd,
            preexec_fn=os.setsid,
        )

        loop = asyncio.get_running_loop()
        loop.add_reader(master, self._on_master_readable)
        self._started = True

    def _on_master_readable(self) -> None:
        if self._master_fd is None:
            return
        try:
            data = os.read(self._master_fd, 4096)
        except (BlockingIOError, OSError):
            return
        if not data:
            return
        self._buffer.extend(data)
        text = data.decode("utf-8", errors="replace")
        for cb in list(self._listeners):
            try:
                cb(text)
            except Exception:
                # A broken listener must not break the read loop.
                pass

    async def write_input(self, data: str) -> None:
        if not self._started or self._master_fd is None:
            await self.start()
        assert self._master_fd is not None
        os.write(self._master_fd, data.encode("utf-8", errors="replace"))

    async def execute(self, command: str, timeout: int = 60) -> tuple[str, int]:
        async with self._exec_lock:
            if not self._started:
                await self.start()
            assert self._master_fd is not None

            sentinel = f"__MOC_DONE_{uuid.uuid4().hex}__"
            # Capture exit code and update our cwd mirror in one round-trip.
            wrapped = (
                f"{command}\n"
                f"__moc_rc=$?; "
                f"printf '\\n%s:%s:%s\\n' '{sentinel}' \"$__moc_rc\" \"$(pwd)\"\n"
            )

            # Snapshot buffer length so we slice only this command's output.
            start_pos = len(self._buffer)
            os.write(self._master_fd, wrapped.encode("utf-8"))

            try:
                exit_code, new_cwd = await asyncio.wait_for(
                    self._await_sentinel(sentinel, start_pos),
                    timeout=timeout,
                )
            except asyncio.TimeoutError:
                return (
                    f"Error: Command timed out after {timeout} seconds",
                    -1,
                )

            self._cwd = new_cwd
            raw = self._buffer[start_pos:].decode("utf-8", errors="replace")
            cleaned = self._strip_output(raw, sentinel)
            return cleaned, exit_code

    async def _await_sentinel(
        self, sentinel: str, start_pos: int
    ) -> tuple[int, str]:
        """Poll the buffer until the sentinel line appears."""
        pattern = re.compile(
            rf"{re.escape(sentinel)}:(-?\d+):([^\n]*)"
        )
        while True:
            tail = self._buffer[start_pos:].decode("utf-8", errors="replace")
            match = pattern.search(tail)
            if match:
                return int(match.group(1)), match.group(2)
            await asyncio.sleep(0.02)

    @staticmethod
    def _strip_output(raw: str, sentinel: str) -> str:
        # Drop everything from the sentinel onwards (it's our marker, not output).
        idx = raw.find(sentinel)
        if idx != -1:
            raw = raw[:idx]
        # Strip ANSI escapes and stray CRs so the agent gets clean text.
        cleaned = _ANSI_ESCAPE.sub("", raw)
        return cleaned.strip()

    def add_output_listener(self, listener: OutputListener) -> None:
        if listener not in self._listeners:
            self._listeners.append(listener)

    def remove_output_listener(self, listener: OutputListener) -> None:
        try:
            self._listeners.remove(listener)
        except ValueError:
            pass

    async def close(self) -> None:
        if not self._started:
            return
        self._started = False

        loop = asyncio.get_running_loop()
        if self._master_fd is not None:
            try:
                loop.remove_reader(self._master_fd)
            except Exception:
                pass

        if self._proc is not None and self._proc.returncode is None:
            try:
                self._proc.terminate()
                await asyncio.wait_for(self._proc.wait(), timeout=2)
            except (asyncio.TimeoutError, ProcessLookupError):
                try:
                    self._proc.kill()
                except ProcessLookupError:
                    pass

        for fd in (self._master_fd, self._slave_fd):
            if fd is not None:
                try:
                    os.close(fd)
                except OSError:
                    pass
        self._master_fd = None
        self._slave_fd = None
        self._proc = None

    # Helper used by tests.
    def __repr__(self) -> str:  # pragma: no cover - trivial
        return (
            f"PosixPtyShell(shell={self._shell_path!r}, "
            f"started={self._started}, cwd={self._cwd!r})"
        )
