"""Terminal WebSocket API endpoint.

Provides a WebSocket interface for real-time terminal I/O,
allowing the frontend xterm.js terminal to execute commands
on the backend and receive streaming output.
"""

import asyncio
import subprocess
import uuid
from typing import Any

import structlog
from fastapi import APIRouter, WebSocket, WebSocketDisconnect

logger = structlog.get_logger()

ws_router = APIRouter(tags=["websocket"])

# Track active terminal sessions
_terminal_sessions: dict[str, "TerminalSession"] = {}


class TerminalSession:
    """Manages a single terminal session.

    Runs commands via subprocess and streams output back
    through the WebSocket connection.
    """

    def __init__(self, session_id: str, working_dir: str | None = None) -> None:
        """Initialize a terminal session.

        Args:
            session_id: Unique session identifier.
            working_dir: Default working directory for commands.
        """
        self.session_id = session_id
        self.working_dir = working_dir
        self._process: subprocess.Popen | None = None
        self._env: dict[str, str] | None = None

    async def execute(
        self,
        command: str,
        timeout: int = 60,
    ) -> dict[str, Any]:
        """Execute a command and return the result.

        Args:
            command: The shell command to execute.
            timeout: Maximum execution time in seconds.

        Returns:
            Dictionary with stdout, stderr, and return code.
        """
        loop = asyncio.get_event_loop()

        try:
            process = await loop.run_in_executor(
                None,
                lambda: subprocess.Popen(
                    command,
                    shell=True,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    cwd=self.working_dir,
                    env=self._env,
                ),
            )
            self._process = process

            try:
                stdout, stderr = await asyncio.wait_for(
                    loop.run_in_executor(None, process.communicate),
                    timeout=timeout,
                )
            except asyncio.TimeoutError:
                process.kill()
                return {
                    "stdout": "",
                    "stderr": f"Command timed out after {timeout}s",
                    "returncode": -1,
                }

            self._process = None

            return {
                "stdout": stdout.decode("utf-8", errors="replace"),
                "stderr": stderr.decode("utf-8", errors="replace"),
                "returncode": process.returncode,
            }
        except Exception as e:
            return {
                "stdout": "",
                "stderr": str(e),
                "returncode": -1,
            }

    def kill(self) -> None:
        """Kill the currently running process."""
        if self._process and self._process.poll() is None:
            self._process.kill()
            self._process = None


@ws_router.websocket("/ws/terminal")
async def terminal_websocket(websocket: WebSocket):
    """WebSocket endpoint for terminal I/O.

    Protocol:
    - Client sends: {"type": "execute", "command": "...", "timeout": 60}
    - Client sends: {"type": "kill"}
    - Server sends: {"type": "output", "stdout": "...", "stderr": "...", "returncode": 0}
    - Server sends: {"type": "error", "message": "..."}
    """
    await websocket.accept()
    session_id = str(uuid.uuid4())

    import os

    working_dir = os.getenv("PROJECT_ROOT", os.getcwd())
    session = TerminalSession(session_id=session_id, working_dir=working_dir)
    _terminal_sessions[session_id] = session

    log = logger.bind(session_id=session_id, component="terminal-ws")
    log.info("terminal_session_started")

    try:
        while True:
            data = await websocket.receive_json()
            msg_type = data.get("type")

            if msg_type == "execute":
                command = data.get("command", "")
                timeout = data.get("timeout", 60)

                if not command.strip():
                    await websocket.send_json({
                        "type": "error",
                        "message": "Empty command",
                    })
                    continue

                log.info("executing_command", command=command[:100])
                result = await session.execute(command, timeout=timeout)

                await websocket.send_json({
                    "type": "output",
                    "stdout": result["stdout"],
                    "stderr": result["stderr"],
                    "returncode": result["returncode"],
                })

            elif msg_type == "kill":
                session.kill()
                await websocket.send_json({
                    "type": "output",
                    "stdout": "",
                    "stderr": "[Process killed]",
                    "returncode": -1,
                })

            elif msg_type == "ping":
                await websocket.send_json({"type": "pong"})

            else:
                await websocket.send_json({
                    "type": "error",
                    "message": f"Unknown message type: {msg_type}",
                })

    except WebSocketDisconnect:
        log.info("terminal_session_disconnected")
    except Exception as e:
        log.error("terminal_session_error", error=str(e))
    finally:
        session.kill()
        _terminal_sessions.pop(session_id, None)
        log.info("terminal_session_cleaned_up")
