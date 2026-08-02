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
        assert "--allow-blocking" in cmd
        assert "--no-reload" in cmd

    def test_command_can_disable_allow_blocking(self) -> None:
        server = LangGraphServer(allow_blocking=False)
        assert "--allow-blocking" not in server._build_command()

    def test_command_reload_enabled_drops_no_reload(self) -> None:
        server = LangGraphServer(reload=True)
        assert "--no-reload" not in server._build_command()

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
    @staticmethod
    def _fake_client() -> MagicMock:
        fake = MagicMock()
        fake.threads.create = AsyncMock(return_value={"thread_id": "t"})
        fake.runs.wait = AsyncMock(return_value={"messages": []})
        return fake

    def test_invoke_builds_input_and_thread(self) -> None:
        fake = self._fake_client()
        client = RemoteAgentClient("http://localhost:2024", graph_name="coding_agent", client=fake)

        import asyncio

        asyncio.run(client.invoke("hello", "thread-1"))
        args, kwargs = fake.runs.wait.call_args
        expected_tid = RemoteAgentClient._normalize_thread_id("thread-1")
        assert args[0] == expected_tid
        assert args[1] == "coding_agent"
        assert kwargs["input"] == {"messages": [{"role": "user", "content": "hello"}]}
        fake.threads.create.assert_awaited_once_with(
            thread_id=expected_tid, if_exists="raise"
        )

    def test_thread_id_normalization(self) -> None:
        import uuid

        native = str(uuid.uuid4())
        assert RemoteAgentClient._normalize_thread_id(native) == native
        mapped = RemoteAgentClient._normalize_thread_id("session-a")
        assert uuid.UUID(mapped)
        assert mapped == RemoteAgentClient._normalize_thread_id("session-a")
        assert mapped != RemoteAgentClient._normalize_thread_id("session-b")

    def test_thread_created_once_per_session(self) -> None:
        fake = self._fake_client()
        client = RemoteAgentClient("http://localhost:2024", graph_name="coding_agent", client=fake)

        import asyncio

        async def two_calls() -> None:
            await client.invoke("a", "same-thread")
            await client.invoke("b", "same-thread")

        asyncio.run(two_calls())
        fake.threads.create.assert_awaited_once()
        assert fake.runs.wait.await_count == 2

    async def test_stream_yields_chunks(self) -> None:
        fake = self._fake_client()

        async def fake_run_stream(tid, graph, input, stream_mode):
            yield {"chunk": 1}
            yield {"chunk": 2}

        fake.runs.stream = fake_run_stream
        client = RemoteAgentClient("http://localhost:2024", graph_name="coding_agent", client=fake)

        chunks = [c async for c in client.stream("hi", "t-2")]
        assert chunks == [{"chunk": 1}, {"chunk": 2}]

    async def test_resume_sends_command(self) -> None:
        fake = self._fake_client()
        client = RemoteAgentClient("http://localhost:2024", graph_name="coding_agent", client=fake)

        await client.resume("yes", "thread-1")
        args, kwargs = fake.runs.wait.call_args
        expected_tid = RemoteAgentClient._normalize_thread_id("thread-1")
        assert args[0] == expected_tid
        assert kwargs["command"] == {"resume": "yes"}

    def test_default_graph_name(self) -> None:
        with patch("langgraph_sdk.get_client") as mock_get:
            RemoteAgentClient("http://localhost:2024")
            mock_get.assert_called_once_with(url="http://localhost:2024")
