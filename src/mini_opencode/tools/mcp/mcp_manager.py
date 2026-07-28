"""MCP 工具管理器 - 支持动态加载和热更新 MCP 工具，集成安全治理机制。"""

import asyncio
import hashlib
import json
import time
from pathlib import Path
from typing import Any, Callable

from langchain.tools import BaseTool
from langchain_mcp_adapters.client import MultiServerMCPClient

from mini_opencode.config import get_config_section, load_config
from mini_opencode.config.config import resolve_config_path
from .governor import SecurityGovernor
from .security_policy import ToolSecurityPolicy


class MCPToolManager:
    """管理 MCP 工具的生命周期，支持动态加载和热更新，集成安全治理。"""

    def __init__(self, security_enabled: bool = True):
        """初始化 MCP 工具管理器。

        Args:
            security_enabled: 是否启用安全治理(默认启用)
        """
        self._tools: list[BaseTool] = []
        self._client: MultiServerMCPClient | None = None
        self._config_path: Path | None = None
        self._watch_task: asyncio.Task | None = None
        self._last_modified: float = 0
        self._callbacks: list[Callable[[list[BaseTool]], None]] = []
        self._running: bool = False
        self._last_servers: dict[str, Any] = {}

        # 安全治理器
        self._security_enabled = security_enabled
        self._governor: SecurityGovernor | None = None
        if security_enabled:
            self._init_governor()

    def _init_governor(self) -> None:
        """初始化安全治理器。"""
        # 加载自定义安全策略(从配置文件)
        custom_policies = self._load_security_policies()

        self._governor = SecurityGovernor(
            audit_log_dir=".logs/mcp_audit",
            custom_policies=custom_policies,
        )

        # 为每个已加载的工具注册策略
        for tool in self._tools:
            self._governor.register_tool(tool.name)

    def _load_security_policies(self) -> list[ToolSecurityPolicy]:
        """从配置文件加载自定义安全策略。"""
        policies_config = get_config_section(["tools", "mcp_security", "policies"])
        if not policies_config or not isinstance(policies_config, list):
            return []

        policies = []
        for policy_dict in policies_config:
            try:
                policy = ToolSecurityPolicy.from_dict(policy_dict)
                policies.append(policy)
            except Exception:
                # 策略解析失败不影响其他策略
                pass

        return policies

    @property
    def governor(self) -> SecurityGovernor | None:
        """获取安全治理器实例。"""
        return self._governor

    @property
    def security_enabled(self) -> bool:
        """是否启用安全治理。"""
        return self._security_enabled

    async def _close_client(self) -> None:
        """Safely close the existing MCP client connection."""
        if self._client is not None:
            try:
                # MultiServerMCPClient may expose __aexit__ or close()
                closer = getattr(self._client, "__aexit__", None)
                if callable(closer):
                    await closer(None, None, None)
                elif hasattr(self._client, "close"):
                    await self._client.close()
            except Exception:
                pass  # Best-effort cleanup
            self._client = None

    async def load_tools(self) -> list[BaseTool]:
        """从配置文件加载 MCP 工具。"""
        servers = get_config_section(["tools", "mcp_servers"])
        if not servers:
            await self._close_client()
            self._tools = []
            self._last_servers = {}
            return self._tools

        try:
            await self._close_client()
            client = MultiServerMCPClient(servers)
            self._tools = await client.get_tools()
            self._client = client
            self._last_servers = dict(servers)

            # 注册工具到安全治理器
            if self._security_enabled and self._governor:
                for tool in self._tools:
                    self._governor.register_tool(tool.name)
        except Exception as e:
            raise RuntimeError(f"Failed to load MCP tools: {e}") from e

        return self._tools

    @property
    def tools(self) -> list[BaseTool]:
        """获取当前加载的 MCP 工具列表。"""
        return self._tools

    async def safe_execute_tool(
        self,
        tool_name: str,
        args: dict[str, Any],
        user_id: str = "default",
        session_id: str = "",
    ) -> tuple[bool, Any, str | None]:
        """安全执行工具调用(经过权限验证和审计)。

        Args:
            tool_name: 工具名称
            args: 调用参数
            user_id: 用户ID
            session_id: 会话ID

        Returns:
            (是否允许, 执行结果, 阻断原因)
        """
        if not self._security_enabled or not self._governor:
            # 未启用安全治理,直接返回允许
            self._record_tool_metrics(tool_name, success=True, latency_ms=0)
            return True, None, None

        # 验证调用
        start_time = time.monotonic()

        allowed, block_reason = self._governor.validate_call(
            tool_name=tool_name,
            args=args,
            user_id=user_id,
            session_id=session_id,
        )

        latency_ms = (time.monotonic() - start_time) * 1000

        if not allowed:
            self._record_tool_metrics(
                tool_name, success=False, latency_ms=latency_ms,
                blocked=True, error_type="security_blocked",
            )
            return False, None, block_reason

        self._record_tool_metrics(tool_name, success=True, latency_ms=latency_ms)
        return True, None, None

    def _compute_server_fingerprints(self, servers: dict[str, Any]) -> dict[str, str]:
        """Compute a hash fingerprint for each server configuration."""
        fingerprints: dict[str, str] = {}
        for name, config in servers.items():
            config_str = json.dumps(config, sort_keys=True, default=str)
            fingerprints[name] = hashlib.md5(config_str.encode()).hexdigest()[:8]
        return fingerprints

    async def get_reload_diff(self) -> dict[str, list[str]]:
        """Compare current config servers with cached state.

        Returns:
            ``{"added": [...], "removed": [...], "changed": [...], "unchanged": [...]}``
        """
        current_servers = get_config_section(["tools", "mcp_servers"]) or {}
        current_fp = self._compute_server_fingerprints(current_servers)
        old_fp = self._compute_server_fingerprints(self._last_servers)

        current_names = set(current_fp.keys())
        old_names = set(old_fp.keys())

        added = sorted(current_names - old_names)
        removed = sorted(old_names - current_names)
        changed = sorted(
            n for n in current_names & old_names if current_fp[n] != old_fp[n]
        )
        unchanged = sorted(
            n for n in current_names & old_names if current_fp[n] == old_fp[n]
        )

        return {
            "added": added,
            "removed": removed,
            "changed": changed,
            "unchanged": unchanged,
        }

    async def reload_tools(self) -> list[BaseTool]:
        """重新加载 MCP 工具（热更新）。"""
        old_tools = self._tools.copy()

        try:
            await self.load_tools()

            # 通知所有回调
            for callback in self._callbacks:
                callback(self._tools)

            return self._tools
        except Exception as e:
            # 如果重新加载失败，恢复旧工具
            self._tools = old_tools
            raise RuntimeError(f"Failed to reload MCP tools: {e}") from e

    def on_tools_updated(self, callback: Callable[[list[BaseTool]], None]) -> None:
        """注册工具更新回调函数。"""
        self._callbacks.append(callback)

    def remove_callback(self, callback: Callable[[list[BaseTool]], None]) -> None:
        """移除工具更新回调函数。"""
        if callback in self._callbacks:
            self._callbacks.remove(callback)

    async def start_watching(self, config_path: str | Path | None = None) -> None:
        """启动配置文件监听器。"""
        if config_path is None:
            import os
            config_path = os.getenv("MINI_OPENCODE_CONFIG", "config.yaml")

        self._config_path = resolve_config_path(config_path)
        self._running = True

        self._watch_task = asyncio.create_task(self._watch_config())

    async def stop_watching(self) -> None:
        """停止配置文件监听器。"""
        self._running = False
        if self._watch_task:
            self._watch_task.cancel()
            try:
                await self._watch_task
            except asyncio.CancelledError:
                pass
            self._watch_task = None

    async def _watch_config(self) -> None:
        """监听配置文件变化并自动重新加载工具。

        Uses both mtime polling and server-config diffing to avoid
        unnecessary reloads when unrelated config sections change.
        """
        if not self._config_path or not self._config_path.exists():
            return

        while self._running:
            try:
                current_mtime = self._config_path.stat().st_mtime

                if current_mtime > self._last_modified and self._last_modified != 0:
                    # Debounce: wait for write to complete
                    await asyncio.sleep(0.5)

                    # Reload config cache
                    load_config()

                    # Only reload if MCP server config actually changed
                    new_servers = get_config_section(["tools", "mcp_servers"]) or {}
                    if new_servers != self._last_servers:
                        await self.reload_tools()

                self._last_modified = current_mtime

            except FileNotFoundError:
                # 配置文件被删除，清空工具
                self._tools = []
                self._last_servers = {}
                for callback in self._callbacks:
                    callback(self._tools)
            except Exception:
                # 记录错误但不中断监听
                pass

            # 每秒检查一次
            await asyncio.sleep(1)

    def get_security_stats(self, hours: int = 24) -> dict[str, Any]:
        """获取安全统计信息。

        Args:
            hours: 统计最近N小时的数据

        Returns:
            统计信息字典
        """
        if not self._security_enabled or not self._governor:
            return {"security_enabled": False}

        return self._governor.get_security_stats(hours=hours)

    def export_security_policies(self) -> list[dict[str, Any]]:
        """导出安全策略配置。"""
        if not self._governor:
            return []
        return self._governor.export_policies()

    @staticmethod
    def _record_tool_metrics(
        tool_name: str,
        success: bool,
        latency_ms: float,
        error_type: str | None = None,
        blocked: bool = False,
    ) -> None:
        """记录工具调用指标到评估系统。

        Args:
            tool_name: 工具名称
            success: 是否成功
            latency_ms: 调用耗时(毫秒)
            error_type: 错误类型
            blocked: 是否被安全治理阻断
        """
        try:
            from mini_opencode.services.evaluation import get_metrics_collector

            collector = get_metrics_collector()
            collector.record_tool_call(
                tool_name=tool_name,
                success=success,
                latency_ms=latency_ms,
                error_type=error_type,
                blocked=blocked,
            )
        except Exception:
            pass  # 指标记录不应影响工具执行

    async def close(self) -> None:
        """彻底关闭 MCP 工具管理器，释放所有资源。

        执行顺序：
        1. 停止配置文件监听
        2. 取消 watch task
        3. 清空工具和回调列表
        4. 关闭安全治理器审计日志
        """
        # 先停止监听
        await self.stop_watching()

        # 关闭 MCP 客户端连接
        await self._close_client()

        # 清空工具列表，释放引用
        self._tools.clear()
        self._callbacks.clear()

        # 释放安全治理器引用
        self._governor = None

    async def __aenter__(self) -> "MCPToolManager":
        """异步上下文管理器入口。"""
        await self.load_tools()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
        """异步上下文管理器出口。"""
        await self.close()


# 全局 MCP 工具管理器实例
_global_manager: MCPToolManager | None = None


def get_mcp_manager() -> MCPToolManager:
    """获取全局 MCP 工具管理器实例。"""
    global _global_manager
    if _global_manager is None:
        _global_manager = MCPToolManager()
    return _global_manager


async def reload_mcp_tools() -> list[BaseTool]:
    """便捷函数：重新加载 MCP 工具。"""
    manager = get_mcp_manager()
    return await manager.reload_tools()
