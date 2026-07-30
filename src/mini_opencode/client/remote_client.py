"""RemoteGraph client wrapper for Client-Server mode (P2 T2.4).

TUI 通过 ``RemoteGraph`` 连接 LangGraph API server，实现 Agent 与客户端解耦。
真实连接需常驻 server（☁️ 云端），本地仅验证客户端封装与参数装配逻辑。
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any, cast

from langchain_core.runnables import RunnableConfig
from langgraph.pregel.remote import RemoteGraph


class RemoteAgentClient:
    """Thin wrapper around ``RemoteGraph`` for invoking a remote agent graph."""

    def __init__(
        self,
        server_url: str,
        graph_name: str = "agent",
        *,
        graph: Any | None = None,
    ) -> None:
        """Construct the client.

        Args:
            server_url: Base URL of the LangGraph API server.
            graph_name: Registered graph name (from ``langgraph.json``).
            graph: Pre-built graph override (for testing); when ``None`` a
                ``RemoteGraph`` is created against ``server_url``.
        """
        self._server_url = server_url
        self._graph_name = graph_name
        self._graph = graph if graph is not None else RemoteGraph(graph_name, url=server_url)

    @staticmethod
    def _config(thread_id: str) -> RunnableConfig:
        return cast("RunnableConfig", {"configurable": {"thread_id": thread_id}})

    @staticmethod
    def _input(message: str) -> dict[str, Any]:
        return {"messages": [{"role": "user", "content": message}]}

    async def invoke(self, message: str, thread_id: str) -> dict[str, Any]:
        """Send a message and return the full response."""
        return await self._graph.ainvoke(
            self._input(message), config=self._config(thread_id)
        )

    async def stream(self, message: str, thread_id: str) -> AsyncIterator[Any]:
        """Stream response chunks for a message."""
        async for chunk in self._graph.astream(
            self._input(message), config=self._config(thread_id)
        ):
            yield chunk
