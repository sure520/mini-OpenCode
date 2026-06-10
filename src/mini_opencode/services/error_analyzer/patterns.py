"""Error patterns for cross-language classification.

Each pattern is a (regex, language_hint) tuple. The regex should match
the most significant line of a stacktrace or error message.
"""

from __future__ import annotations

import re

_ANY = r".*?"

ERROR_PATTERNS: list[tuple[str, str, str]] = [
    # --- Python ---
    (r"SyntaxError:\s*(.+)", "python", "SYNTAX"),
    (r"IndentationError:\s*(.+)", "python", "SYNTAX"),
    (r"TypeError:\s*(.+)", "python", "TYPE"),
    (r"ValueError:\s*(.+)", "python", "TYPE"),
    (r"KeyError:\s*(.+)", "python", "TYPE"),
    (r"IndexError:\s*(.+)", "python", "TYPE"),
    (r"AttributeError:\s*(.+)", "python", "TYPE"),
    (r"NameError:\s*(.+)", "python", "TYPE"),
    (r"ImportError:\s*(.+)", "python", "IMPORT"),
    (r"ModuleNotFoundError:\s*(.+)", "python", "IMPORT"),
    (r"ZeroDivisionError:\s*(.+)", "python", "RUNTIME"),
    (r"FileNotFoundError:\s*(.+)", "python", "NOT_FOUND"),
    (r"PermissionError:\s*(.+)", "python", "PERMISSION"),
    (r"OSError:\s*(.+)", "python", "RUNTIME"),
    (r"RuntimeError:\s*(.+)", "python", "RUNTIME"),
    (r"AssertionError:\s*(.+)", "python", "ASSERTION"),
    (r"RecursionError:\s*(.+)", "python", "RUNTIME"),
    (r"MemoryError:\s*(.+)", "python", "RUNTIME"),
    (r"KeyboardInterrupt", "python", "RUNTIME"),
    # --- Python traceback file:line ---
    (r'File\s+"(.+?)",\s*line\s+(\d+)', "python", "GENERIC"),
    # --- JavaScript/TypeScript ---
    (r"SyntaxError:\s*(.+)", "javascript", "SYNTAX"),
    (r"TypeError:\s*(.+)", "javascript", "TYPE"),
    (r"ReferenceError:\s*(.+)", "javascript", "TYPE"),
    (r"RangeError:\s*(.+)", "javascript", "TYPE"),
    (r"URIError:\s*(.+)", "javascript", "TYPE"),
    (r"EvalError:\s*(.+)", "javascript", "RUNTIME"),
    (r"Cannot find module\s+'(.+)'", "javascript", "IMPORT"),
    (r"Module not found:\s*(.+)", "javascript", "IMPORT"),
    (r"ENOENT:\s*(.+)", "javascript", "NOT_FOUND"),
    (r"EACCES:\s*(.+)", "javascript", "PERMISSION"),
    (r"EPERM:\s*(.+)", "javascript", "PERMISSION"),
    (r"ECONNREFUSED", "javascript", "NETWORK"),
    (r"ENOTFOUND", "javascript", "NETWORK"),
    (r"ETIMEDOUT", "javascript", "NETWORK"),
    # --- Rust ---
    (r"error\[E(\d+)\]:\s*(.+)", "rust", "SYNTAX"),
    (r"error:\s*could not compile", "rust", "SYNTAX"),
    # --- Go ---
    (r"\.go:(\d+):(\d+):\s*(.+)", "go", "SYNTAX"),
    (r"cannot use\s+(.+)", "go", "TYPE"),
    # --- Bash/Shell ---
    (r"command not found:?\s*(\S*)", "shell", "NOT_FOUND"),
    (r"No such file or directory", "shell", "NOT_FOUND"),
    (r"Permission denied", "shell", "PERMISSION"),
    (r"cannot create directory", "shell", "PERMISSION"),
    (r"not a directory", "shell", "TYPE"),
    # --- Git ---
    (r"fatal:\s*not a git repository", "git", "NOT_FOUND"),
    (r"fatal:\s*(.+)", "git", "RUNTIME"),
    # --- Generic / pip / npm ---
    (r"Could not find a version that satisfies", "pip", "NOT_FOUND"),
    (r"ERROR:\s*Could not find", "pip", "NOT_FOUND"),
    (r"npm ERR!\s*(.+)", "npm", "RUNTIME"),
    (r"error:\s*externally-managed-environment", "pip", "PERMISSION"),
    # --- Network ---
    (r"Connection refused", "generic", "NETWORK"),
    (r"Network is unreachable", "generic", "NETWORK"),
    (r"Could not resolve host", "generic", "NETWORK"),
    (r"Temporary failure in name resolution", "generic", "NETWORK"),
    (r"SSL:\s*(.+)", "generic", "NETWORK"),
    (r"TLS:\s*(.+)", "generic", "NETWORK"),
    (r"timed? ?out", "generic", "NETWORK"),
]

_RETRYABLE_CATEGORIES = frozenset({
    "SYNTAX", "TYPE", "RUNTIME", "IMPORT", "ASSERTION", "NOT_FOUND",
})


def is_retryable(category: str) -> bool:
    """Check whether errors of this category can be retried."""
    return category in _RETRYABLE_CATEGORIES


def extract_file_location(error_text: str) -> tuple[str | None, int | None]:
    """Try to extract (file_path, line_number) from an error message."""
    # Python: File "path", line N
    m = re.search(r'File\s+"(.+?)",\s*line\s+(\d+)', error_text)
    if m:
        return m.group(1), int(m.group(2))
    # Rust: --> path:N:M
    m = re.search(r"-->\s*(\S+):(\d+):\d+", error_text)
    if m:
        return m.group(1), int(m.group(2))
    # Go: path.go:N:M
    m = re.search(r'(\S+\.go):(\d+):\d+', error_text)
    if m:
        return m.group(1), int(m.group(2))
    return None, None
