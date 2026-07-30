"""P2 T2.4 Client-Server 测试：进程管理逻辑 + RemoteGraph 客户端封装。

真实 server 启动与端到端连接为 ☁️ 云端遗留（需常驻 langgraph dev server）；
本地仅验证进程管理状态机与客户端参数装配。
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from mini_opencode.client.remote_client import RemoteAgentClient
from mini_opencode.server.langgraph_server import LangGraphServer


class TestLangGraphServer:
    def test_url_composition(self) -> None:
        server = LangGraphServer(host="127.0.0.1", port=2024)
        assert server.url == "http://127.0.0.1:2024"

    def test_command_includes_host_port(self) -> None:
        server = LangGraphServer(host="0.0.0.0", port=9999)
        cmd = server._build_command()
        assert cmd[:2] == ["langgraph", "dev"]
        assert "0.0.0.0" in cmd
        assert "9999" in cmd
        assert "--no-browser" in cmd

    def test_not_running_initially(self) -> None:
        assert LangGraphServer().is_running is False

    def test_start_sets_running(self) -> None:
        server = LangGraphServer()
        fake_proc = MagicMock()
        fake_proc.poll.return_value = None
        with patch(
            "mini_opencode.server.langgraph_server.subprocess.Popen",
            return_value=fake_proc,
        ):
            server.start(wait=False)
        assert server.is_running is True

    def test_start_rejects_double_start(self) -> None:
        server = LangGraphServer()
        fake_proc = MagicMock()
        fake_proc.poll.return_value = None
        with patch(
            "mini_opencode.server.langgraph_server.subprocess.Popen",
            return_value=fake_proc,
        ):
            server.start(wait=False)
            with pytest.raises(RuntimeError, match="already running"):
                server.start(wait=False)

    def test_wait_ready_success(self) -> None:
        server = LangGraphServer()
        fake_proc = MagicMock()
        fake_proc.poll.return_value = None
        with (
            patch(
                "mini_opencode.server.langgraph_server.subprocess.Popen",
                return_value=fake_proc,
            ),
            patch.object(LangGraphServer, "_probe", return_value=True),
        ):
            server.start(wait=True, timeout=5)
        assert server.is_running is True

    def test_wait_ready_timeout_stops_process(self) -> None:
        server = LangGraphServer()
        fake_proc = MagicMock()
        fake_proc.poll.return_value = None
        with (
            patch(
                "mini_opencode.server.langgraph_server.subprocess.Popen",
                return_value=fake_proc,
            ),
            patch.object(LangGraphServer, "_probe", return_value=False),
            patch("mini_opencode.server.langgraph_server.time.sleep"),
        ):
            with pytest.raises(RuntimeError, match="not ready"):
                server.start(wait=True, timeout=0)
        fake_proc.terminate.assert_called()

    def test_stop_terminates(self) -> None:
        server = LangGraphServer()
        fake_proc = MagicMock()
        fake_proc.poll.return_value = None
        with patch(
            "mini_opencode.server.langgraph_server.subprocess.Popen",
            return_value=fake_proc,
        ):
            server.start(wait=False)
        server.stop()
        fake_proc.terminate.assert_called_once()

    def test_stop_noop_when_not_started(self) -> None:
        LangGraphServer().stop()  # must not raise


class TestRemoteAgentClient:
    def test_invoke_builds_config_and_input(self) -> None:
        fake_graph = MagicMock()
        fake_graph.ainvoke = AsyncMock(return_value={"messages": []})
        client = RemoteAgentClient("http://localhost:2024", graph=fake_graph)

        import asyncio

        asyncio.run(client.invoke("hello", "thread-1"))
        args, kwargs = fake_graph.ainvoke.call_args
        assert args[0] == {"messages": [{"role": "user", "content": "hello"}]}
        assert kwargs["config"] == {"configurable": {"thread_id": "thread-1"}}

    async def test_stream_yields_chunks(self) -> None:
        fake_graph = MagicMock()

        async def fake_astream(inp, config):
            yield {"chunk": 1}
            yield {"chunk": 2}

        fake_graph.astream = fake_astream
        client = RemoteAgentClient("http://localhost:2024", graph=fake_graph)

        chunks = [c async for c in client.stream("hi", "t-2")]
        assert chunks == [{"chunk": 1}, {"chunk": 2}]

    def test_default_graph_name(self) -> None:
        with patch("mini_opencode.client.remote_client.RemoteGraph") as mock_rg:
            RemoteAgentClient("http://localhost:2024")
            mock_rg.assert_called_once_with("agent", url="http://localhost:2024")
