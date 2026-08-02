"""P2 T2.4 RemoteGraph 远程客户端集成测试（☁️ 云端）。

依赖常驻 ``langgraph dev`` server（tests/conftest.py 的 ``dev_server``
会话级 fixture）与真实 LLM API。验证 ``RemoteAgentClient`` 的连接、
invoke/stream 调用与 thread 级会话保持。
"""

from __future__ import annotations

import os
import urllib.request
import uuid

import pytest

from mini_opencode.client.remote_client import RemoteAgentClient
from mini_opencode.server.langgraph_server import LangGraphServer

pytestmark = [
    pytest.mark.integration,
    pytest.mark.slow,
    pytest.mark.skipif(
        not os.getenv("DEEPSEEK_API_KEY"),
        reason="DEEPSEEK_API_KEY not configured",
    ),
]

GRAPH_NAME = "coding_agent"


@pytest.fixture
def client(dev_server: LangGraphServer) -> RemoteAgentClient:
    return RemoteAgentClient(dev_server.url, graph_name=GRAPH_NAME)


class TestServerConnection:
    def test_server_is_running(self, dev_server: LangGraphServer) -> None:
        assert dev_server.is_running

    def test_health_endpoint_responds(self, dev_server: LangGraphServer) -> None:
        with urllib.request.urlopen(f"{dev_server.url}/ok", timeout=5) as resp:
            assert resp.status == 200

    def test_graph_registered_on_server(self, dev_server: LangGraphServer) -> None:
        import json

        req = urllib.request.Request(
            f"{dev_server.url}/assistants/search",
            data=b"{}",
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            assistants = json.loads(resp.read())
        assert GRAPH_NAME in {a["graph_id"] for a in assistants}


class TestRemoteInvocation:
    async def test_invoke_returns_ai_reply(self, client: RemoteAgentClient) -> None:
        result = await client.invoke(
            "Reply with exactly the single word: PONG", f"remote-invoke-{uuid.uuid4().hex[:8]}"
        )
        messages = result["messages"]
        assert len(messages) >= 2
        assert messages[-1]["type"] == "ai"
        assert "PONG" in messages[-1]["content"]

    async def test_stream_yields_chunks(self, client: RemoteAgentClient) -> None:
        chunks = [
            c
            async for c in client.stream(
                "Reply with exactly the single word: STREAMED",
                f"remote-stream-{uuid.uuid4().hex[:8]}",
            )
        ]
        assert chunks
        text = str(chunks)
        assert "STREAMED" in text

    async def test_thread_persists_conversation_state(
        self, client: RemoteAgentClient
    ) -> None:
        thread = f"remote-thread-memory-{uuid.uuid4().hex[:8]}"
        await client.invoke(
            "Remember this codeword: ZANZIBAR-7. Just acknowledge briefly.", thread
        )
        result = await client.invoke(
            "What is the codeword I told you? Reply with the codeword only.", thread
        )
        assert "ZANZIBAR-7" in result["messages"][-1]["content"]

    async def test_separate_threads_are_isolated(self, client: RemoteAgentClient) -> None:
        suffix = uuid.uuid4().hex[:8]
        await client.invoke(
            "Remember this codeword: KILIMANJARO-9. Just acknowledge briefly.",
            f"remote-thread-a-{suffix}",
        )
        result = await client.invoke(
            "If I previously told you a codeword in this conversation, reply with it; "
            "otherwise reply with exactly: NO-CODEWORD",
            f"remote-thread-b-{suffix}",
        )
        assert "KILIMANJARO-9" not in result["messages"][-1]["content"]
