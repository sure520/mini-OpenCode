import datetime
import json
import os
from pathlib import Path
from typing import Any

from langchain_core.messages import (
    BaseMessage,
    message_to_dict,
    messages_from_dict,
)

from mini_opencode.models.ids import SessionId


class HistoryManager:
    """Manages JSON-based session history archives.

    Receives its storage directory from the caller (typically ``ProjectPaths.history_dir``),
    ensuring all path decisions are centralized in ``ProjectPaths``.

    Supports two storage locations:
    - ``history_dir/``: regular session JSON archives (one per session)
    - ``history_dir/archive/``: pre-compression archives (cumulative, merged)
    """

    def __init__(self, history_dir: str | Path) -> None:
        """Initialize with an explicit history directory.

        Args:
            history_dir: Path to the directory for session history files.
                Typically ``ProjectPaths.history_dir``.
        """
        self.history_dir = Path(history_dir)
        try:
            self.history_dir.mkdir(parents=True, exist_ok=True)
        except Exception:
            # Fallback to local directory if home is not writable
            self.history_dir = Path(".history")
            self.history_dir.mkdir(parents=True, exist_ok=True)

        # Archive subdirectory for pre-compression snapshots
        self._archive_dir = self.history_dir / "archive"
        try:
            self._archive_dir.mkdir(parents=True, exist_ok=True)
        except Exception:
            pass

    def save_session(
        self,
        messages: list[BaseMessage],
        session_id: SessionId | None = None,
        project_root: str | Path | None = None,
    ) -> str:
        if not session_id:
            session_id = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")

        filepath = self.history_dir / f"{session_id}.json"
        data = [message_to_dict(m) for m in messages]

        # Add metadata if needed
        full_data = {
            "session_id": session_id,
            "timestamp": datetime.datetime.now().isoformat(),
            "project_root": str(project_root) if project_root else None,
            "messages": data,
        }

        with open(filepath, "w", encoding="utf-8") as f:
            json.dump(full_data, f, ensure_ascii=False, indent=2)
        return str(filepath)

    def list_sessions(self, project_root: str | Path | None = None) -> list[dict[str, str | float]]:
        sessions = []
        if not self.history_dir.exists():
            return []

        target_root = str(Path(project_root).resolve()) if project_root else None

        for p in self.history_dir.glob("*.json"):
            try:
                with open(p, "r", encoding="utf-8") as f:
                    data = json.load(f)

                    if target_root:
                        session_root = data.get("project_root")
                        if not session_root:
                            continue
                        if str(Path(session_root).resolve()) != target_root:
                            continue

                    sessions.append(
                        {
                            "id": p.stem,
                            "path": str(p),
                            "timestamp": data.get("timestamp", ""),
                            "mtime": os.path.getmtime(p),
                            "preview": self._get_preview(data.get("messages", [])),
                        }
                    )
            except Exception:
                continue

        return sorted(sessions, key=lambda x: x["mtime"], reverse=True)

    def load_session(self, session_id: SessionId) -> list[BaseMessage]:
        filepath = self.history_dir / f"{session_id}.json"
        if not filepath.exists():
            # Try as full path
            filepath = Path(session_id)
            if not filepath.exists():
                raise FileNotFoundError(f"Session {session_id} not found")

        with open(filepath, "r", encoding="utf-8") as f:
            data = json.load(f)

        messages_data = data.get("messages", [])
        return messages_from_dict(messages_data)

    # ==================== Pre-compression Archive ====================

    def archive_messages(
        self,
        messages: list[BaseMessage],
        session_id: SessionId,
        project_root: str | Path | None = None,
    ) -> str:
        """Archive complete messages before context compression.

        Saves a snapshot to ``{history_dir}/archive/{session_id}.json``.
        If an archive already exists for this session, the new messages
        are merged (appended) to the existing rounds, preserving the full
        conversation history across multiple compression events.

        Args:
            messages: The complete message list to archive.
            session_id: Session identifier.
            project_root: Project root for metadata.

        Returns:
            The archive file path as a string.
        """
        if not session_id:
            session_id = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")

        filepath = self._archive_dir / f"{session_id}.json"
        data = [message_to_dict(m) for m in messages]

        # Load existing archive rounds if present
        rounds: list[dict[str, Any]] = []
        if filepath.exists():
            try:
                with open(filepath, "r", encoding="utf-8") as f:
                    existing = json.load(f)
                rounds = existing.get("rounds", [])
            except (json.JSONDecodeError, OSError):
                rounds = []

        # Append new round
        rounds.append({
            "timestamp": datetime.datetime.now().isoformat(),
            "message_count": len(data),
            "messages": data,
        })

        full_data = {
            "session_id": session_id,
            "project_root": str(project_root) if project_root else None,
            "compression_rounds": len(rounds),
            "rounds": rounds,
        }

        with open(filepath, "w", encoding="utf-8") as f:
            json.dump(full_data, f, ensure_ascii=False, indent=2)

        return str(filepath)

    def load_archive(self, session_id: SessionId) -> list[BaseMessage]:
        """Load complete messages from the pre-compression archive.

        Returns messages from the **latest** archive round, which contains
        the most complete snapshot of the conversation before the most
        recent compression event.

        Args:
            session_id: Session identifier.

        Returns:
            The message list from the latest archive round, or empty list
            if no archive exists.
        """
        filepath = self._archive_dir / f"{session_id}.json"
        if not filepath.exists():
            return []

        try:
            with open(filepath, "r", encoding="utf-8") as f:
                data = json.load(f)

            rounds = data.get("rounds", [])
            if not rounds:
                return []

            # Use the latest round (most complete snapshot)
            latest = rounds[-1]
            messages_data = latest.get("messages", [])
            return messages_from_dict(messages_data)
        except (json.JSONDecodeError, OSError, KeyError):
            return []

    def _get_preview(self, messages: list[dict[str, Any]]) -> str:
        for msg in messages:
            if msg.get("type") == "human":
                content = msg.get("data", {}).get("content", "")
                if isinstance(content, list):
                    # Handle multimodal content if any
                    content = str(content)
                return (content[:50] + "...") if len(content) > 50 else str(content)
        return "No human message"
