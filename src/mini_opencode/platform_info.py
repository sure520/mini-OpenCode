"""Platform detection utilities for system prompt injection.

Provides platform-specific information (OS, shell) so LLM agents can
generate appropriate commands from the start without trial-and-error.
"""

import sys


def get_platform_info() -> str:
    """Generate a platform description for injection into system prompts.

    The returned string describes the current OS and shell so the LLM can
    generate platform-appropriate commands from the start, rather than
    relying on trial-and-error or tool-layer translation.

    Returns:
        A Markdown-formatted string describing the platform and shell conventions.
    """
    if sys.platform == "win32":
        return (
            "You are running on **Windows** with **PowerShell** as the default shell.\n"
            "Commands MUST use PowerShell syntax:\n"
            "- Use `;` to chain commands (NOT `&&` or `||`)\n"
            "- Use `Get-ChildItem` or `ls` for directory listing\n"
            "- Use `Select-String` or `findstr` for text search\n"
            "- Use `Get-Content` or `cat` for reading files\n"
            "- Use `Test-Path` to check if files/directories exist\n"
            "- For conditional fallback, use: `cmd1; if ($LASTEXITCODE -ne 0) { cmd2 }`"
        )
    return (
        "You are running on **Linux/macOS** with **Bash** as the default shell.\n"
        "Commands use standard Unix/Bash syntax:\n"
        "- Use `&&` and `||` to chain commands with conditional logic\n"
        "- Use `ls`, `cat`, `grep`, `find` for file operations"
    )
