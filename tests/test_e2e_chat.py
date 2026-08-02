"""P2 T2.4 端到端对话测试（☁️ 云端全链路）。

常驻 ``langgraph dev`` server + ``RemoteAgentClient`` + 真实 LLM + 工具执行：
对话经 HTTP 到达 server 内的 Agent 环路，由 LLM 决策调用文件工具落盘到
PROJECT_ROOT，再由测试在宿主机侧核验，覆盖 Client-Server 全链路。
"""

from __future__ import annotations

import os
import uuid
from pathlib import Path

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


async def _invoke_approving(
    client: RemoteAgentClient, message: str, thread_id: str, max_rounds: int = 8
) -> dict:
    """Invoke and auto-approve HITL tool confirmations (模拟用户点“确认”）。"""
    result = await client.invoke(message, thread_id)
    rounds = 0
    while "__interrupt__" in result and rounds < max_rounds:
        result = await client.resume("yes", thread_id)
        rounds += 1
    return result


@pytest.fixture(scope="module")
def project_root() -> Path:
    root = os.getenv("PROJECT_ROOT")
    if not root or not Path(root).is_dir():
        pytest.skip("PROJECT_ROOT not configured for the dev server")
    return Path(root)


@pytest.fixture
def client(dev_server: LangGraphServer) -> RemoteAgentClient:
    return RemoteAgentClient(dev_server.url, graph_name=GRAPH_NAME)


class TestE2EConversation:
    async def test_multi_turn_context_retention(self, client: RemoteAgentClient) -> None:
        thread = f"e2e-conv-{uuid.uuid4().hex[:8]}"
        await client.invoke(
            "My favorite number is 1729. Just acknowledge briefly, do not use tools.",
            thread,
        )
        result = await client.invoke(
            "What is my favorite number? Reply with the number only.", thread
        )
        assert "1729" in result["messages"][-1]["content"]

    async def test_stream_full_chat_turn(self, client: RemoteAgentClient) -> None:
        thread = f"e2e-stream-{uuid.uuid4().hex[:8]}"
        chunks = [
            c
            async for c in client.stream(
                "Reply with exactly the single word: E2E-STREAM-OK", thread
            )
        ]
        assert chunks
        assert "E2E-STREAM-OK" in str(chunks)


class TestE2EToolChain:
    async def test_agent_writes_file_to_project(
        self, client: RemoteAgentClient, project_root: Path
    ) -> None:
        token = uuid.uuid4().hex[:12]
        target = project_root / f"e2e_write_{token}.txt"
        thread = f"e2e-write-{token}"
        result = await _invoke_approving(
            client,
            f"Use your file write tool to create the file {target} containing "
            f"exactly this single line of text: E2E-TOKEN-{token}\n"
            "After the file is written, reply with exactly: DONE",
            thread,
        )
        assert result["messages"][-1]["type"] == "ai"
        assert target.exists(), "agent did not create the file on disk"
        assert f"E2E-TOKEN-{token}" in target.read_text(encoding="utf-8")
        target.unlink()

    async def test_agent_reads_file_from_project(
        self, client: RemoteAgentClient, project_root: Path
    ) -> None:
        token = uuid.uuid4().hex[:12]
        source = project_root / f"e2e_read_{token}.txt"
        source.write_text(f"secret-payload: {token}\n", encoding="utf-8")
        thread = f"e2e-read-{token}"
        try:
            result = await _invoke_approving(
                client,
                f"Use your file read tool to read {source} and reply with the exact "
                "value after 'secret-payload: ' and nothing else.",
                thread,
            )
            assert token in result["messages"][-1]["content"]
        finally:
            source.unlink()

    async def test_multi_turn_tool_workflow_same_thread(
        self, client: RemoteAgentClient, project_root: Path
    ) -> None:
        token = uuid.uuid4().hex[:12]
        target = project_root / f"e2e_flow_{token}.py"
        thread = f"e2e-flow-{token}"
        try:
            await _invoke_approving(
                client,
                f"Create the file {target} with a python function "
                "`def greet(name): return f'hello {name}'` using your file tools. "
                "Reply DONE when finished.",
                thread,
            )
            assert target.exists(), "turn 1 did not create the file"
            await _invoke_approving(
                client,
                "Now edit that same file you just created: add a second function "
                "`def farewell(name): return f'bye {name}'` below the first one. "
                "Reply DONE when finished.",
                thread,
            )
            content = target.read_text(encoding="utf-8")
            assert "def greet" in content
            assert "def farewell" in content
        finally:
            if target.exists():
                target.unlink()
