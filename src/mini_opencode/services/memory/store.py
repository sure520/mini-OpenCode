"""MemoryStore — Agent-driven, file-backed persistent memory as a MemoryProvider.

Two stores:
  - MEMORY.md: agent's personal notes (environment facts, project conventions, tool quirks)
  - USER.md: user profile (preferences, communication style, workflow habits)

Both are injected into the system prompt as a frozen snapshot at session start.
Mid-session writes update files on disk immediately (durable) but do NOT change
the system prompt — this preserves the prefix cache for the entire session.
The snapshot refreshes on the next session start.

Entry delimiter: § (section sign). Entries can be multiline.
Character limits (not tokens) because char counts are model-independent.

Design:
- Single `memory` tool with action parameter: add, replace, remove
- replace/remove use short unique substring matching (not full text or IDs)
- Frozen snapshot pattern: system prompt is stable, tool responses show live state
- Atomic writes: tempfile + os.replace (Windows compatible)
- File locks: fcntl(Unix) / msvcrt(Windows)
- Security scanning: all writes checked before persistence
"""

from __future__ import annotations

import json
import logging
import os
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from .provider import MemoryProvider
from .security import scan_memory_content

# fcntl is Unix-only; on Windows use msvcrt for file locking
_msvcrt = None
try:
    import fcntl as _fcntl
except ImportError:
    _fcntl = None
    try:
        import msvcrt as _msvcrt
    except ImportError:
        pass

logger = logging.getLogger(__name__)

ENTRY_DELIMITER = "\n§\n"

# Tool schema exposed to the agent
MEMORY_TOOL_SCHEMA: dict[str, Any] = {
    "name": "memory",
    "description": (
        "Manage your persistent memory. Two stores:\n"
        "- 'memory': your personal notes (facts, conventions, observations)\n"
        "- 'user': user profile (preferences, style, habits)\n\n"
        "Actions: add, replace, remove.\n"
        "Memory persists across sessions. Be concise — space is limited.\n"
        "Use replace/remove with a SHORT unique substring from the target entry."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "enum": ["add", "replace", "remove"],
                "description": "Operation to perform.",
            },
            "target": {
                "type": "string",
                "enum": ["memory", "user"],
                "description": "Which store to operate on.",
            },
            "content": {
                "type": "string",
                "description": "Content to add (for 'add' action) or new content (for 'replace' action).",
            },
            "old_text": {
                "type": "string",
                "description": "Short unique substring identifying the entry to replace/remove.",
            },
        },
        "required": ["action", "target"],
    },
}


class MemoryStore(MemoryProvider):
    """Bounded, file-persisted agent memory implementing the MemoryProvider interface.

    Maintains two parallel states:
      - _system_prompt_snapshot: frozen at load time, used for system prompt injection.
        Never mutated mid-session. Keeps prefix cache stable.
      - memory_entries / user_entries: live state, mutated by tool calls, persisted to disk.
        Tool responses always reflect this live state.
    """

    def __init__(
        self,
        storage_dir: Path | str | None = None,
        memory_char_limit: int = 2200,
        user_char_limit: int = 1375,
    ) -> None:
        self._storage_dir = Path(storage_dir) if storage_dir else None
        self.memory_entries: list[str] = []
        self.user_entries: list[str] = []
        self.memory_char_limit = memory_char_limit
        self.user_char_limit = user_char_limit
        self._system_prompt_snapshot: dict[str, str] = {"memory": "", "user": ""}
        self._session_id: str = ""

    # -- MemoryProvider interface --------------------------------------------

    @property
    def name(self) -> str:
        return "builtin"

    def is_available(self) -> bool:
        """Always available — file-based, no external deps."""
        return True

    async def initialize(self, session_id: str, **kwargs) -> None:
        """Load from disk and capture frozen snapshot."""
        self._session_id = session_id

        # Allow storage_dir override from kwargs
        if "project_root" in kwargs and self._storage_dir is None:
            self._storage_dir = Path(kwargs["project_root"]) / ".mini-opencode" / "memory"

        if self._storage_dir is None:
            self._storage_dir = Path.cwd() / ".mini-opencode" / "memory"

        self._load_from_disk()

    def system_prompt_block(self) -> str:
        """Return frozen snapshot for system prompt injection."""
        parts: list[str] = []
        for target in ("memory", "user"):
            block = self._system_prompt_snapshot.get(target, "")
            if block:
                parts.append(block)
        return "\n\n".join(parts)

    async def prefetch(self, query: str, *, session_id: str = "") -> str:
        """No prefetch needed — builtin memory is in system prompt."""
        return ""

    async def sync_turn(
        self,
        user_content: str,
        assistant_content: str,
        *,
        session_id: str = "",
    ) -> None:
        """No-op — agent manages memory via tool calls."""

    def get_tool_schemas(self) -> list[dict[str, Any]]:
        return [MEMORY_TOOL_SCHEMA]

    async def handle_tool_call(
        self, tool_name: str, args: dict[str, Any], **kwargs
    ) -> str:
        """Route memory tool actions."""
        if tool_name != "memory":
            raise NotImplementedError(f"Unknown tool: {tool_name}")

        action = args.get("action", "")
        target = args.get("target", "memory")
        content = args.get("content", "")
        old_text = args.get("old_text", "")

        if action == "add":
            result = self._add(target, content)
        elif action == "replace":
            result = self._replace(target, old_text, content)
        elif action == "remove":
            result = self._remove(target, old_text)
        else:
            result = {"success": False, "error": f"Unknown action: {action}"}

        return json.dumps(result, ensure_ascii=False)

    async def shutdown(self) -> None:
        """No resources to clean up."""

    # -- Core operations -----------------------------------------------------

    def _add(self, target: str, content: str) -> dict[str, Any]:
        """Append a new entry. Returns error if it would exceed the char limit."""
        content = content.strip()
        if not content:
            return {"success": False, "error": "Content cannot be empty."}

        scan_error = scan_memory_content(content)
        if scan_error:
            return {"success": False, "error": scan_error}

        with self._file_lock(self._path_for(target)):
            self._reload_target(target)
            entries = self._entries_for(target)
            limit = self._char_limit(target)

            # Reject exact duplicates
            if content in entries:
                return self._success_response(target, "Entry already exists (no duplicate added).")

            # Check capacity
            new_entries = entries + [content]
            new_total = len(ENTRY_DELIMITER.join(new_entries))

            if new_total > limit:
                current = self._char_count(target)
                return {
                    "success": False,
                    "error": (
                        f"Memory at {current:,}/{limit:,} chars. "
                        f"Adding this entry ({len(content)} chars) would exceed the limit. "
                        f"Replace or remove existing entries first."
                    ),
                    "current_entries": entries,
                    "usage": f"{current:,}/{limit:,}",
                }

            entries.append(content)
            self._set_entries(target, entries)
            self._save_to_disk(target)

        return self._success_response(target, "Entry added.")

    def _replace(self, target: str, old_text: str, new_content: str) -> dict[str, Any]:
        """Find entry containing old_text substring, replace it with new_content."""
        old_text = old_text.strip()
        new_content = new_content.strip()
        if not old_text:
            return {"success": False, "error": "old_text cannot be empty."}
        if not new_content:
            return {"success": False, "error": "new_content cannot be empty. Use 'remove' to delete."}

        scan_error = scan_memory_content(new_content)
        if scan_error:
            return {"success": False, "error": scan_error}

        with self._file_lock(self._path_for(target)):
            self._reload_target(target)
            entries = self._entries_for(target)
            matches = [(i, e) for i, e in enumerate(entries) if old_text in e]

            if not matches:
                return {"success": False, "error": f"No entry matched '{old_text}'."}

            if len(matches) > 1:
                unique_texts = set(e for _, e in matches)
                if len(unique_texts) > 1:
                    previews = [e[:80] + ("..." if len(e) > 80 else "") for _, e in matches]
                    return {
                        "success": False,
                        "error": f"Multiple entries matched '{old_text}'. Be more specific.",
                        "matches": previews,
                    }

            idx = matches[0][0]
            limit = self._char_limit(target)

            # Check capacity with replacement
            test_entries = entries.copy()
            test_entries[idx] = new_content
            new_total = len(ENTRY_DELIMITER.join(test_entries))

            if new_total > limit:
                return {
                    "success": False,
                    "error": (
                        f"Replacement would put memory at {new_total:,}/{limit:,} chars. "
                        f"Shorten the new content or remove other entries first."
                    ),
                }

            entries[idx] = new_content
            self._set_entries(target, entries)
            self._save_to_disk(target)

        return self._success_response(target, "Entry replaced.")

    def _remove(self, target: str, old_text: str) -> dict[str, Any]:
        """Remove the entry containing old_text substring."""
        old_text = old_text.strip()
        if not old_text:
            return {"success": False, "error": "old_text cannot be empty."}

        with self._file_lock(self._path_for(target)):
            self._reload_target(target)
            entries = self._entries_for(target)
            matches = [(i, e) for i, e in enumerate(entries) if old_text in e]

            if not matches:
                return {"success": False, "error": f"No entry matched '{old_text}'."}

            if len(matches) > 1:
                unique_texts = set(e for _, e in matches)
                if len(unique_texts) > 1:
                    previews = [e[:80] + ("..." if len(e) > 80 else "") for _, e in matches]
                    return {
                        "success": False,
                        "error": f"Multiple entries matched '{old_text}'. Be more specific.",
                        "matches": previews,
                    }

            idx = matches[0][0]
            entries.pop(idx)
            self._set_entries(target, entries)
            self._save_to_disk(target)

        return self._success_response(target, "Entry removed.")

    # -- File I/O helpers ----------------------------------------------------

    def _load_from_disk(self) -> None:
        """Load entries from MEMORY.md and USER.md, capture system prompt snapshot."""
        self._storage_dir.mkdir(parents=True, exist_ok=True)

        self.memory_entries = self._read_file(self._storage_dir / "MEMORY.md")
        self.user_entries = self._read_file(self._storage_dir / "USER.md")

        # Deduplicate (preserves order, keeps first occurrence)
        self.memory_entries = list(dict.fromkeys(self.memory_entries))
        self.user_entries = list(dict.fromkeys(self.user_entries))

        # Capture frozen snapshot
        self._system_prompt_snapshot = {
            "memory": self._render_block("memory", self.memory_entries),
            "user": self._render_block("user", self.user_entries),
        }

    def _path_for(self, target: str) -> Path:
        if target == "user":
            return self._storage_dir / "USER.md"
        return self._storage_dir / "MEMORY.md"

    def _reload_target(self, target: str) -> None:
        """Re-read entries from disk into in-memory state (under file lock)."""
        fresh = self._read_file(self._path_for(target))
        fresh = list(dict.fromkeys(fresh))
        self._set_entries(target, fresh)

    def _save_to_disk(self, target: str) -> None:
        """Persist entries using atomic tempfile + os.replace."""
        self._storage_dir.mkdir(parents=True, exist_ok=True)
        self._write_file(self._path_for(target), self._entries_for(target))

    def _entries_for(self, target: str) -> list[str]:
        return self.user_entries if target == "user" else self.memory_entries

    def _set_entries(self, target: str, entries: list[str]) -> None:
        if target == "user":
            self.user_entries = entries
        else:
            self.memory_entries = entries

    def _char_count(self, target: str) -> int:
        entries = self._entries_for(target)
        return len(ENTRY_DELIMITER.join(entries)) if entries else 0

    def _char_limit(self, target: str) -> int:
        return self.user_char_limit if target == "user" else self.memory_char_limit

    def _success_response(self, target: str, message: str = "") -> dict[str, Any]:
        entries = self._entries_for(target)
        current = self._char_count(target)
        limit = self._char_limit(target)
        pct = min(100, int((current / limit) * 100)) if limit > 0 else 0
        resp: dict[str, Any] = {
            "success": True,
            "target": target,
            "entries": entries,
            "usage": f"{pct}% — {current:,}/{limit:,} chars",
            "entry_count": len(entries),
        }
        if message:
            resp["message"] = message
        return resp

    def _render_block(self, target: str, entries: list[str]) -> str:
        """Render a system prompt block with header and usage indicator."""
        if not entries:
            return ""
        limit = self._char_limit(target)
        content = ENTRY_DELIMITER.join(entries)
        current = len(content)
        pct = min(100, int((current / limit) * 100)) if limit > 0 else 0

        if target == "user":
            header = f"USER PROFILE (who the user is) [{pct}% — {current:,}/{limit:,} chars]"
        else:
            header = f"MEMORY (your personal notes) [{pct}% — {current:,}/{limit:,} chars]"

        separator = "═" * 46
        return f"{separator}\n{header}\n{separator}\n{content}"

    @staticmethod
    @contextmanager
    def _file_lock(path: Path):
        """Acquire an exclusive file lock for read-modify-write safety."""
        lock_path = path.with_suffix(path.suffix + ".lock")
        lock_path.parent.mkdir(parents=True, exist_ok=True)

        if _fcntl is None and _msvcrt is None:
            yield
            return

        if _msvcrt and (not lock_path.exists() or lock_path.stat().st_size == 0):
            lock_path.write_text(" ", encoding="utf-8")

        fd = open(lock_path, "r+" if _msvcrt else "a+", encoding="utf-8")
        try:
            if _fcntl:
                _fcntl.flock(fd, _fcntl.LOCK_EX)
            else:
                fd.seek(0)
                _msvcrt.locking(fd.fileno(), _msvcrt.LK_LOCK, 1)
            yield
        finally:
            if _fcntl:
                _fcntl.flock(fd, _fcntl.LOCK_UN)
            elif _msvcrt:
                try:
                    fd.seek(0)
                    _msvcrt.locking(fd.fileno(), _msvcrt.LK_UNLCK, 1)
                except (OSError, IOError):
                    pass
            fd.close()

    @staticmethod
    def _read_file(path: Path) -> list[str]:
        """Read a memory file and split into entries."""
        if not path.exists():
            return []
        try:
            raw = path.read_text(encoding="utf-8")
        except (OSError, IOError):
            return []
        if not raw.strip():
            return []
        entries = [e.strip() for e in raw.split(ENTRY_DELIMITER)]
        return [e for e in entries if e]

    @staticmethod
    def _write_file(path: Path, entries: list[str]) -> None:
        """Write entries using atomic temp-file + os.replace."""
        content = ENTRY_DELIMITER.join(entries) if entries else ""
        try:
            fd_num, tmp_path = tempfile.mkstemp(
                dir=str(path.parent), suffix=".tmp", prefix=".mem_"
            )
            try:
                with os.fdopen(fd_num, "w", encoding="utf-8") as f:
                    f.write(content)
                os.replace(tmp_path, path)
            except BaseException:
                # Clean up temp file on failure
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass
                raise
        except OSError as e:
            logger.error("Failed to write memory file %s: %s", path, e)
