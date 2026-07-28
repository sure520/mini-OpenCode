"""Read sessions (threads) from a LangGraph checkpointer.

Works with any BaseCheckpointSaver (MemorySaver, SqliteSaver, ...).
Keeps the SessionsScreen decoupled from the concrete checkpointer.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Iterable

from langchain_core.messages import BaseMessage, HumanMessage


from mini_opencode.models.ids import SessionId
from mini_opencode.models.session import SessionEntry


class SessionHistoryReader:
    """Adapter over a LangGraph checkpointer.

    Tries to use the checkpointer's `list()` method to enumerate threads.
    Falls back to an empty list if the underlying saver doesn't expose one.
    """

    def __init__(self, checkpointer: Any) -> None:
        self._checkpointer = checkpointer

    def list_threads(self, limit: int = 50) -> list[SessionEntry]:
        """Return at most `limit` distinct thread summaries, newest first."""
        seen: dict[str, SessionEntry] = {}
        try:
            iterator = self._iterate_checkpoints()
        except Exception:
            return []

        for tup in iterator:
            thread_id = self._extract_thread_id(tup)
            if not thread_id or thread_id in seen:
                continue
            seen[thread_id] = SessionEntry(
                thread_id=thread_id,
                created_at=self._extract_created_at(tup),
                preview=self._extract_preview(tup),
            )
            if len(seen) >= limit:
                break
        return list(seen.values())

    async def alist_threads(self, limit: int = 50) -> list[SessionEntry]:
        seen: dict[str, SessionEntry] = {}
        try:
            iterator = await self._aiterate_checkpoints()
        except Exception:
            return []

        for tup in iterator:
            thread_id = self._extract_thread_id(tup)
            if not thread_id or thread_id in seen:
                continue
            seen[thread_id] = SessionEntry(
                thread_id=thread_id,
                created_at=self._extract_created_at(tup),
                preview=self._extract_preview(tup),
            )
            if len(seen) >= limit:
                break
        return list(seen.values())

    def delete_thread(self, thread_id: SessionId) -> bool:
        deleter = getattr(self._checkpointer, "delete_thread", None)
        if callable(deleter):
            try:
                deleter(thread_id)
                return True
            except Exception:
                return False
        return self._fallback_delete(thread_id)

    async def adelete_thread(self, thread_id: SessionId) -> bool:
        adeleter = getattr(self._checkpointer, "adelete_thread", None)
        if callable(adeleter):
            try:
                await adeleter(thread_id)
                return True
            except Exception:
                return False
        return self._fallback_delete(thread_id)

    def _fallback_delete(self, thread_id: SessionId) -> bool:
        storage = getattr(self._checkpointer, "storage", None)
        if isinstance(storage, dict):
            removed = False
            for key in list(storage.keys()):
                if isinstance(key, tuple) and key and key[0] == thread_id:
                    storage.pop(key, None)
                    removed = True
                elif key == thread_id:
                    storage.pop(key, None)
                    removed = True
            return removed
        return False

    def get_messages(self, thread_id: SessionId) -> list[BaseMessage]:
        try:
            tup = self._checkpointer.get_tuple(
                {"configurable": {"thread_id": thread_id}}
            )
        except Exception:
            return []
        return self._extract_messages_from_tuple(tup)

    async def aget_messages(self, thread_id: SessionId) -> list[BaseMessage]:
        aget = getattr(self._checkpointer, "aget_tuple", None)
        if not callable(aget):
            return self.get_messages(thread_id)
        try:
            tup = await aget({"configurable": {"thread_id": thread_id}})
        except Exception:
            return []
        return self._extract_messages_from_tuple(tup)

    def _extract_messages_from_tuple(self, tup: Any) -> list[BaseMessage]:
        if not tup:
            return []
        checkpoint = self._checkpoint_dict(tup)
        if not checkpoint:
            return []
        channel_values = checkpoint.get("channel_values") or {}
        messages = channel_values.get("messages") or []
        return [m for m in messages if isinstance(m, BaseMessage)]

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _iterate_checkpoints(self) -> Iterable[Any]:
        list_fn = getattr(self._checkpointer, "list", None)
        if not callable(list_fn):
            return []
        try:
            return list(list_fn(None))
        except TypeError:
            try:
                return list(list_fn())
            except Exception:
                return []
        except Exception:
            return []

    async def _aiterate_checkpoints(self) -> Iterable[Any]:
        alist_fn = getattr(self._checkpointer, "alist", None)
        if not callable(alist_fn):
            return self._iterate_checkpoints()
        try:
            return [cp async for cp in alist_fn(None)]
        except Exception:
            return []

    def _extract_thread_id(self, tup: Any) -> SessionId | None:
        config = getattr(tup, "config", None) or {}
        configurable = config.get("configurable") if isinstance(config, dict) else None
        if isinstance(configurable, dict):
            tid = configurable.get("thread_id")
            if tid:
                return str(tid)
        return None

    def _extract_created_at(self, tup: Any) -> str:
        checkpoint = self._checkpoint_dict(tup)
        ts = (checkpoint or {}).get("ts")
        if isinstance(ts, str):
            return ts.split(".")[0].replace("T", " ")
        return datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    def _extract_preview(self, tup: Any) -> str:
        checkpoint = self._checkpoint_dict(tup)
        if not checkpoint:
            return "(no messages)"
        channel_values = checkpoint.get("channel_values") or {}
        messages = channel_values.get("messages") or []
        for msg in messages:
            if isinstance(msg, HumanMessage):
                content = msg.content
                if isinstance(content, list):
                    # Multimodal: take the first text segment.
                    for part in content:
                        if isinstance(part, dict) and "text" in part:
                            content = part["text"]
                            break
                text = str(content).strip().splitlines()[0] if content else ""
                return text[:60] + ("..." if len(text) > 60 else "") or "(empty)"
        return "(no user message)"

    @staticmethod
    def _checkpoint_dict(tup: Any) -> dict[str, Any]:
        checkpoint = getattr(tup, "checkpoint", None)
        if isinstance(checkpoint, dict):
            return checkpoint
        # Some checkpointers expose attributes directly on the tuple.
        return {
            "channel_values": getattr(tup, "channel_values", None) or {},
            "ts": getattr(tup, "ts", None),
        }
