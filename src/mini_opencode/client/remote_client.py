"""LangGraph API server client for Client-Server mode (P2 T2.4).

TUI 通过 LangGraph API server 连接远程 Agent 图，实现 Agent 与客户端解耦。
使用 ``langgraph_sdk`` 的阻塞式 ``runs.wait`` 完成 invoke/resume，用
``runs.stream`` 完成流式消费——相较 ``RemoteGraph`` 的 SSE join，阻塞式
join 在 ``langgraph dev`` 常驻场景下更稳定（不会因连接复用导致响应错位）。
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from typing import Any, cast


class RemoteAgentClient:
    """Thin wrapper around the LangGraph API server for a remote agent graph."""

    def __init__(
        self,
        server_url: str,
        graph_name: str = "agent",
        *,
        client: Any | None = None,
    ) -> None:
        """Construct the client.

        Args:
            server_url: Base URL of the LangGraph API server.
            graph_name: Registered graph (assistant) name from ``langgraph.json``.
            client: Pre-built ``langgraph_sdk`` client override (for testing);
                when ``None`` one is created against ``server_url``.
        """
        self._server_url = server_url
        self._graph_name = graph_name
        if client is not None:
            self._client = client
        else:
            from langgraph_sdk import get_client

            self._client = get_client(url=server_url)
        self._threads: dict[str, str] = {}

    @staticmethod
    def _normalize_thread_id(thread_id: str) -> str:
        """Map an arbitrary thread id to the UUID form the API server requires.

        LangGraph API server 只接受 UUID 作为 thread_id；非 UUID 输入通过
        uuid5 确定性映射，同一会话名始终指向同一线程。
        """
        try:
            return str(uuid.UUID(thread_id))
        except ValueError:
            return str(uuid.uuid5(uuid.NAMESPACE_URL, f"mini-opencode/thread/{thread_id}"))

    @staticmethod
    def _input(message: str) -> dict[str, Any]:
        return {"messages": [{"role": "user", "content": message}]}

    async def _ensure_thread(self, thread_id: str) -> str:
        """Return the server thread id, creating the thread once per session.

        使用 ``if_exists='raise'`` 而非 ``do_nothing``：对已存在（含历史持久化）
        线程，``do_nothing`` 会让 server 回传线程 state 并因 ``AIMessage`` 无法
        JSON 序列化而 500；``raise`` 只回一个干净的 409，捕获后复用即可。
        """
        from langgraph_sdk.errors import ConflictError

        tid = self._normalize_thread_id(thread_id)
        if tid not in self._threads:
            try:
                await self._client.threads.create(thread_id=tid, if_exists="raise")
            except ConflictError:
                pass
            self._threads[tid] = tid
        return tid

    async def invoke(self, message: str, thread_id: str) -> dict[str, Any]:
        """Send a message and return the full final state (blocking join)."""
        tid = await self._ensure_thread(thread_id)
        result = await self._client.runs.wait(
            tid, self._graph_name, input=self._input(message)
        )
        return cast("dict[str, Any]", result)

    async def resume(self, value: Any, thread_id: str) -> dict[str, Any]:
        """Resume an interrupted run (HITL) with ``value`` as the answer.

        与 TUI 侧 ``Command(resume=answer)`` 对齐：工具确认等 ``__interrupt__``
        挂起后，通过本方法提交答复继续执行。
        """
        tid = await self._ensure_thread(thread_id)
        result = await self._client.runs.wait(
            tid, self._graph_name, command={"resume": value}
        )
        return cast("dict[str, Any]", result)

    async def stream(self, message: str, thread_id: str) -> AsyncIterator[Any]:
        """Stream response chunks for a message."""
        tid = await self._ensure_thread(thread_id)
        async for chunk in self._client.runs.stream(
            tid, self._graph_name, input=self._input(message), stream_mode="values"
        ):
            yield chunk
