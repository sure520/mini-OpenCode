"""Conversation exporter — convert session messages to Markdown or JSON.

Provides a stateless utility for exporting conversation history in
human-readable (Markdown) or machine-readable (JSON) formats.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    HumanMessage,
    ToolMessage,
)


class ConversationExporter:
    """Export conversation messages to Markdown or JSON format.

    All methods are static — no state is held.  The class serves purely
    as a namespace for the export logic.
    """

    # ------------------------------------------------------------------
    # Markdown export
    # ------------------------------------------------------------------

    @staticmethod
    def to_markdown(
        messages: list[BaseMessage],
        session_title: str = "",
    ) -> str:
        """Convert messages to readable Markdown.

        - HumanMessage  → ``## User`` section
        - AIMessage     → ``## Assistant`` section (with tool_calls as code blocks)
        - ToolMessage   → collapsed ``<details>`` block (name + truncated content)
        - Multimodal list content → extract first text segment
        """
        lines: list[str] = []

        # Header
        lines.append("# Conversation Export")
        if session_title:
            lines.append(f"\n**Title:** {session_title}")
        lines.append(f"**Exported:** {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        lines.append(f"**Messages:** {len(messages)}")
        lines.append("\n---\n")

        for msg in messages:
            if isinstance(msg, HumanMessage):
                content = ConversationExporter._extract_text(msg)
                lines.append("## User\n")
                lines.append(content)
                lines.append("")

            elif isinstance(msg, AIMessage):
                content = ConversationExporter._extract_text(msg)
                if content:
                    lines.append("## Assistant\n")
                    lines.append(content)
                    lines.append("")

                # Render tool_calls as code blocks
                if msg.tool_calls:
                    for tc in msg.tool_calls:
                        tc_name = tc.get("name", "unknown")
                        tc_args = tc.get("args", {})
                        lines.append(f"### Tool Call: `{tc_name}`\n")
                        lines.append("```json")
                        lines.append(json.dumps(tc_args, ensure_ascii=False, indent=2))
                        lines.append("```\n")

            elif isinstance(msg, ToolMessage):
                name = getattr(msg, "name", "unknown") or "unknown"
                status = getattr(msg, "status", "success")
                content = ConversationExporter._extract_text(msg)
                # Truncate long tool output
                truncated = len(content) > 200
                preview = content[:200] + "..." if truncated else content
                lines.append(f"<details><summary>Tool Result: <code>{name}</code> ({status})</summary>\n")
                lines.append(f"```\n{preview}\n```")
                if truncated:
                    lines.append(f"\n*({len(content)} characters total, truncated)*")
                lines.append("</details>\n")

        return "\n".join(lines)

    # ------------------------------------------------------------------
    # JSON export
    # ------------------------------------------------------------------

    @staticmethod
    def to_json(
        messages: list[BaseMessage],
        session_id: str = "",
        title: str = "",
    ) -> str:
        """Convert messages to structured JSON.

        Output schema::

            {
                "session_id": "...",
                "title": "...",
                "exported_at": "ISO-8601",
                "message_count": N,
                "messages": [
                    {
                        "role": "user" | "assistant" | "tool",
                        "content": "...",
                        "tool_calls": [...],     // only for assistant
                        "tool_name": "...",       // only for tool
                        "tool_call_id": "...",    // only for tool
                        "status": "..."           // only for tool
                    }
                ]
            }
        """
        exported_messages: list[dict[str, Any]] = []

        for msg in messages:
            entry: dict[str, Any] = {}

            if isinstance(msg, HumanMessage):
                entry["role"] = "user"
                entry["content"] = ConversationExporter._extract_text(msg)

            elif isinstance(msg, AIMessage):
                entry["role"] = "assistant"
                entry["content"] = ConversationExporter._extract_text(msg)
                if msg.tool_calls:
                    entry["tool_calls"] = msg.tool_calls

            elif isinstance(msg, ToolMessage):
                entry["role"] = "tool"
                entry["content"] = ConversationExporter._extract_text(msg)
                entry["tool_name"] = getattr(msg, "name", "")
                entry["tool_call_id"] = getattr(msg, "tool_call_id", "")
                entry["status"] = getattr(msg, "status", "success")

            else:
                # Unknown message type — still include with raw content
                entry["role"] = "unknown"
                entry["content"] = str(getattr(msg, "content", ""))

            # Include additional metadata if available
            if hasattr(msg, "id") and msg.id:
                entry["id"] = msg.id

            exported_messages.append(entry)

        export_data = {
            "session_id": session_id,
            "title": title,
            "exported_at": datetime.now().isoformat(),
            "message_count": len(exported_messages),
            "messages": exported_messages,
        }

        return json.dumps(export_data, ensure_ascii=False, indent=2)

    # ------------------------------------------------------------------
    # File output
    # ------------------------------------------------------------------

    @staticmethod
    def export_to_file(
        content: str,
        fmt: str,
        project_root: str | Path,
        session_id: str,
    ) -> Path:
        """Write export content to a file in ``project_root/exports/``.

        Args:
            content: The formatted export content.
            fmt: File format — ``"md"`` or ``"json"``.
            project_root: The project root directory.
            session_id: Session ID for the filename.

        Returns:
            The absolute path to the exported file.
        """
        exports_dir = Path(project_root) / "exports"
        exports_dir.mkdir(parents=True, exist_ok=True)

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        ext = "json" if fmt == "json" else "md"
        # Truncate session_id for readability
        short_id = session_id[:16] if len(session_id) > 16 else session_id
        filename = f"export_{short_id}_{timestamp}.{ext}"
        filepath = exports_dir / filename

        filepath.write_text(content, encoding="utf-8")
        return filepath

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _extract_text(msg: BaseMessage) -> str:
        """Extract plain text from a message, handling multimodal content."""
        content = getattr(msg, "content", "")
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            # Multimodal: extract first text segment
            for part in content:
                if isinstance(part, dict) and "text" in part:
                    return part["text"]
                if isinstance(part, str):
                    return part
            return str(content)
        return str(content)
