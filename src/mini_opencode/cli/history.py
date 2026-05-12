import datetime
import hashlib
import json
import os
from pathlib import Path
from typing import Any

from langchain_core.messages import (
    BaseMessage,
    message_to_dict,
    messages_from_dict,
)


def _project_slug(project_root: Path) -> str:
    """根据项目根路径生成唯一且可读的目录名。

    格式: {hash8}_{dirname}
    例如: a1b2c3d4_mini-OpenCode
    """
    resolved = str(project_root.resolve())
    hash_part = hashlib.md5(resolved.encode()).hexdigest()[:8]
    name_part = project_root.resolve().name
    return f"{hash_part}_{name_part}"


class HistoryManager:
    def __init__(self, history_dir: str | Path | None = None):
        if history_dir is None:
            # Default to ~/.mini-opencode/history
            self._default_history_dir = Path.home() / ".mini-opencode" / "history"
            self.history_dir = self._default_history_dir
        else:
            self._default_history_dir = Path(history_dir)
            self.history_dir = Path(history_dir)

        try:
            self.history_dir.mkdir(parents=True, exist_ok=True)
        except Exception:
            # Fallback to local directory if home is not writable
            self.history_dir = Path(".history")
            self.history_dir.mkdir(parents=True, exist_ok=True)

    def configure_project_dir(self, project_root: str | Path) -> None:
        """切换 History 目录到项目专属路径。

        调用后，会话历史文件将写入：
        ~/.mini-opencode/projects/{project_slug}/history/

        Args:
            project_root: 项目根目录路径
        """
        root_path = Path(project_root).resolve()
        slug = _project_slug(root_path)
        self.history_dir = (
            Path.home() / ".mini-opencode" / "projects" / slug / "history"
        )
        try:
            self.history_dir.mkdir(parents=True, exist_ok=True)
        except Exception:
            pass  # 保持当前目录不变

    def save_session(
        self,
        messages: list[BaseMessage],
        session_id: str | None = None,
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

    def load_session(self, session_id: str) -> list[BaseMessage]:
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

    def _get_preview(self, messages: list[dict[str, Any]]) -> str:
        for msg in messages:
            if msg.get("type") == "human":
                content = msg.get("data", {}).get("content", "")
                if isinstance(content, list):
                    # Handle multimodal content if any
                    content = str(content)
                return (content[:50] + "...") if len(content) > 50 else str(content)
        return "No human message"
