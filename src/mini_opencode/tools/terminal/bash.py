"""Shell terminal tool for executing commands.

This module provides a terminal tool for executing commands either:
1. In a Docker sandbox (when enabled) - Secure, isolated execution
2. Directly on the host (fallback) - With command filtering for safety

Supports cross-platform execution:
- Windows: PowerShell
- Linux/macOS: Bash
"""

import asyncio
import re
import sys
from typing import Any

from langchain.tools import ToolRuntime, tool

from mini_opencode.config import get_config_section
from mini_opencode.project import project
from mini_opencode.services.shell import get_shared_shell
from mini_opencode.tools.reminders import generate_reminders

from .terminal import CrossPlatformTerminal

# CrossPlatformTerminal kept around for the sandbox-disabled fallback path
# in environments without an event loop (e.g. legacy unit tests).
_legacy_terminal: CrossPlatformTerminal | None = None

# Dangerous command patterns that should be blocked (cross-platform)
DANGEROUS_PATTERNS = [
    # Unix/Linux dangerous patterns
    r"rm\s+-rf\s+/",           # 删除根目录
    r"mkfs\.\w+",              # 格式化文件系统
    r"dd\s+if=.*of=/dev",      # 直接写入设备
    r">\s*/dev/sda",           # 覆盖硬盘
    r":\(\)\{\s*:\|:&\s*\};:", # Fork 炸弹
    r"rm\s+-rf\s+\.",          # 删除当前目录
    r"chmod\s+777\s+/",        # 给根目录设置危险权限
    r"shutdown\s*-h\s+now",     # 立即关机
    r"reboot",                  # 重启系统
    r"poweroff",                # 关机
    # Windows dangerous patterns
    r"format\s+[C-Zc-z]:",     # 格式化硬盘
    r"del\s+/[fqs]\s+/a",      # 强制删除所有文件
    r"rmdir\s+/s\s+/q\s+\\",   # 删除根目录
    r"shutdown\s*/s\s*/t\s+0",  # 立即关机
    r"shutdown\s*/r",           # 重启系统
]

# Unix/Linux allowed commands
ALLOWED_COMMANDS_UNIX = [
    "ls", "cd", "mkdir", "rmdir", "touch", "cp", "mv", "cat",
    "git", "python", "python3", "pip", "pip3", "uv", "make",
    "npm", "yarn", "pnpm",
    "echo", "grep", "find", "head", "tail", "wc", "sort", "uniq",
    "tar", "zip", "unzip", "curl", "wget", "ping", "ps", "top",
    "pwd", "whoami", "date", "uname", "which", "whereis",
]

# Windows PowerShell allowed commands
ALLOWED_COMMANDS_WINDOWS = [
    # PowerShell cmdlets
    "Get-ChildItem", "gci", "ls", "dir",
    "Set-Location", "sl", "cd",
    "New-Item", "ni", "mkdir",
    "Remove-Item", "ri", "rm", "del",
    "Copy-Item", "cp", "copy",
    "Move-Item", "mv", "move",
    "Get-Content", "gc", "cat", "type",
    "git", "python", "python3", "pip", "pip3", "uv", "make",
    "npm", "yarn", "pnpm",
    "Write-Output", "Write-Host", "echo", "Write-Error",
    "Select-String", "sls", "findstr",
    "Get-Location", "pwd",
    "Get-Date", "date",
    "Test-Path",
    "Get-Process", "ps", "tasklist",
    "ping",
]


# Sandbox state
_sandbox_manager: Any = None
_sandbox_enabled: bool | None = None


def _is_sandbox_enabled() -> bool:
    """Check if sandbox execution is enabled in config."""
    global _sandbox_enabled
    if _sandbox_enabled is None:
        sandbox_config = get_config_section(["sandbox"])
        _sandbox_enabled = (
            isinstance(sandbox_config, dict) and sandbox_config.get("enabled", False)
        )
    return _sandbox_enabled


def _get_sandbox_manager() -> Any:
    """Get the sandbox manager instance (lazy initialization)."""
    global _sandbox_manager
    if _sandbox_manager is None and _is_sandbox_enabled():
        try:
            from mini_opencode.tools.sandbox import SandboxManager
            _sandbox_manager = SandboxManager(project_root=project.root_dir)
        except Exception:
            pass
    return _sandbox_manager


def _is_windows() -> bool:
    """Check if running on Windows."""
    return sys.platform == "win32"


def _platform_hint() -> str:
    """Return a platform-aware hint to help the LLM self-correct failed commands.

    This is appended to bash tool error messages so the LLM can
    autonomously adjust command syntax without tool-layer translation.
    """
    if _is_windows():
        return (
            "[Platform: Windows PowerShell. "
            "Hint: Use `;` to chain commands (not `||` or `&&`). "
            "For file listing, prefer the `ls` or `tree` tools over bash.]"
        )
    return "[Platform: Unix/Bash.]"


def _get_allowed_commands() -> list[str]:
    """Get allowed commands for current platform."""
    if _is_windows():
        return ALLOWED_COMMANDS_WINDOWS
    return ALLOWED_COMMANDS_UNIX


def is_dangerous_command(command: str) -> bool:
    """Check if a command is dangerous."""
    for pattern in DANGEROUS_PATTERNS:
        if re.search(pattern, command, re.IGNORECASE):
            return True
    return False


def is_allowed_command(command: str) -> bool:
    """Check if ALL sub-commands in a pipeline/chain are allowed.

    Splits the command on shell operators (;, |, &&, ||) and validates
    that every individual sub-command's first word is in the allowlist.
    This prevents bypasses like ``ls; rm -rf /`` or ``ls && dangerous``.
    """
    allowed_commands = set(_get_allowed_commands())

    # Split on shell chain/pipe operators: ;  |  &&  ||
    # We intentionally keep the regex simple — false positives (blocking
    # a legitimate command) are acceptable; false negatives (allowing a
    # dangerous one) are not.
    segments = re.split(r'[;|]|&&|\|\|', command)

    for segment in segments:
        segment = segment.strip()
        if not segment:
            continue
        # Handle leading environment assignments (e.g. VAR=val cmd ...)
        words = segment.split()
        first_word = words[0] if words else ""
        # Skip env-var assignments like `FOO=bar`
        while '=' in first_word and not first_word.startswith('=') and len(words) > 1:
            words = words[1:]
            first_word = words[0]
        if first_word not in allowed_commands:
            return False
    return True


@tool("bash")
def bash_tool(
    runtime: ToolRuntime,
    command: str,
    reset_cwd: bool | None = False,
    timeout: int | None = 60,
    use_sandbox: bool | None = None,
) -> str:
    """Execute a shell command, optionally in a sandboxed environment.

    Use this tool to perform:
    - Create directories
    - Install dependencies
    - Start development server
    - Run tests and linting
    - Git operations

    Never use this tool to perform any harmful or dangerous operations.

    - Use `ls`, `grep` and `tree` tools for file system operations instead of this tool.
    - Use `write` tool to create new files.

    Args:
        command: The command to execute.
        reset_cwd: Whether to reset the current working directory to the project root directory.
        timeout: Maximum time to wait for the command to complete (in seconds). Default is 60.
        use_sandbox: Whether to use sandbox execution. None = auto-detect from config.

    Returns:
        str: The command output if successful, or error message if failed
    """
    reminders = generate_reminders(runtime)

    # Security checks
    command = command.strip()
    if not command:
        return f"Error: Empty command.{reminders}"

    # Determine whether to use sandbox
    should_use_sandbox = use_sandbox if use_sandbox is not None else _is_sandbox_enabled()

    if should_use_sandbox:
        # Try sandbox execution
        result = _execute_in_sandbox(command, timeout or 60)
        if result is not None:
            return f"```\n{result}\n```{reminders}"
        # Fall through to direct execution if sandbox failed

    # Direct execution with safety checks
    # Check for dangerous commands
    if is_dangerous_command(command):
        cmd_preview = command[:120] + "..." if len(command) > 120 else command
        return (
            f"Error: Command blocked for security reasons. "
            f"This command could cause system damage.\n"
            f"Blocked command: {cmd_preview}\n"
            f"{_platform_hint()}{reminders}"
        )

    # Check if command is allowed
    if not is_allowed_command(command):
        cmd_preview = command[:120] + "..." if len(command) > 120 else command
        return (
            f"Error: Command not allowed. "
            f"Only basic file operations, package management, "
            f"and development commands are permitted.\n"
            f"Rejected command: {cmd_preview}\n"
            f"{_platform_hint()}{reminders}"
        )

    output = _run_via_shared_shell(command, reset_cwd or False, timeout or 60)
    return f"```\n{output}\n```{reminders}"


def _run_via_shared_shell(command: str, reset_cwd: bool, timeout: int) -> str:
    """Execute via the SharedShell so the user terminal stays in sync.

    Falls back to a legacy CrossPlatformTerminal when no event loop exists
    (e.g. unit tests that import this module synchronously).
    """
    global _legacy_terminal

    shell = get_shared_shell()
    if reset_cwd:
        # Best-effort reset: change back to project root inside the shell.
        try:
            _run_coroutine_blocking(
                shell.execute(f'cd "{project.root_dir}"', timeout=5)
            )
        except Exception:
            pass

    try:
        output, exit_code = _run_coroutine_blocking(
            shell.execute(command, timeout=timeout)
        )
    except RuntimeError:
        # No event loop and we can't create one (e.g. nested loop). Fall
        # back to the legacy non-shared terminal so we never lose the
        # ability to run commands.
        if _legacy_terminal is None or reset_cwd:
            _legacy_terminal = CrossPlatformTerminal(project.root_dir)
        return _legacy_terminal.execute(command, timeout=timeout)

    if exit_code not in (0, None):
        cmd_preview = command[:150] + "..." if len(command) > 150 else command
        error_output = output if output else f"[exit code {exit_code}, no output]"
        return (
            f"{error_output}\n"
            f"[Command failed (exit code {exit_code}): {cmd_preview}]\n"
            f"[SelfHeal: exit_code={exit_code}, command={cmd_preview}]\n"
            f"{_platform_hint()}"
        )
    return output


def _run_coroutine_blocking(coro: Any) -> Any:
    """Run an awaitable from sync code, regardless of loop state."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)

    # Already inside an event loop: schedule on it and wait synchronously
    # via a fresh loop in a worker thread. LangGraph tool calls execute on
    # a worker thread so this path is the common one in production.
    import concurrent.futures

    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(asyncio.run, coro)
        return future.result()


def _execute_in_sandbox(command: str, timeout: int) -> str | None:
    """Execute command in sandbox if available.

    Args:
        command: The command to execute.
        timeout: Execution timeout in seconds.

    Returns:
        Command output string, or None if sandbox execution failed.
    """
    manager = _get_sandbox_manager()
    if manager is None or not manager.is_enabled:
        return None

    try:
        # Run async sandbox execution in sync context
        loop = asyncio.new_event_loop()
        try:
            result = loop.run_until_complete(
                manager.execute(command, timeout=timeout)
            )
            if result.success:
                return result.stdout or result.output
            else:
                return f"[Sandbox] {result.output or result.error_message}"
        finally:
            loop.close()
    except Exception:
        # Log and fall through to direct execution
        return None
