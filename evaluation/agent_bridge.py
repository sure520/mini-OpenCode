"""Agent bridge — wraps LangGraph astream into an eval-friendly interface.

将 LangGraph 的异步流式接口桥接为评测运行器可用的同步结果。

职责:
1. 构造 LangGraph 输入并驱动 astream
2. 聚合 AIMessageChunk 为完整文本输出
3. 从 AIMessage.tool_calls 和 ToolMessage 中提取工具调用轨迹
4. 可选收集原始 Message 对象列表（用于 LangSmith trajectory 评估）
5. 支持超时控制
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from typing import Any

import structlog
from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    HumanMessage,
    ToolMessage,
)

logger = structlog.get_logger(__name__)


@dataclass
class AgentBridgeResult:
    """Agent 桥接层的返回结果。

    Attributes:
        output: 聚合后的完整文本输出
        tool_trace: 工具调用轨迹（call + result 交替）
        elapsed_ms: 总耗时（毫秒）
        timed_out: 是否超时
        error: 错误信息（如有）
        messages: 原始 LangChain Message 对象列表（用于 trajectory 评估，
            仅当 invoke(collect_messages=True) 时填充）
    """

    output: str
    tool_trace: list[dict[str, Any]]
    elapsed_ms: float
    timed_out: bool
    error: str | None = None
    messages: list[BaseMessage] = field(default_factory=list)


class AgentBridge:
    """将 LangGraph astream 桥接为评测友好的接口。

    可以独立于 AgentController/TUI 工作，适用于 CI 评测场景。
    """

    def __init__(
        self,
        agent_graph: Any,
        config: dict[str, Any] | None = None,
    ) -> None:
        """初始化 Agent 桥接层。

        Args:
            agent_graph: LangGraph compiled graph（如 create_agent 返回值）
            config: LangGraph 运行配置（recursion_limit 等）
        """
        self._agent = agent_graph
        self._config = config or {"recursion_limit": 200}

    async def invoke(
        self,
        prompt: str,
        timeout_seconds: int = 300,
        collect_messages: bool = False,
    ) -> AgentBridgeResult:
        """调用 agent 并收集完整结果。

        Args:
            prompt: 用户输入文本
            timeout_seconds: 超时时间
            collect_messages: 是否收集原始 LangChain Message 对象列表。
                设为 True 时，结果中的 ``messages`` 字段将包含完整的消息历史，
                可用于 LangSmith trajectory 评估。默认为 False 以保持向后兼容。

        Returns:
            AgentBridgeResult 包含输出、工具轨迹和耗时
        """
        user_message = HumanMessage(content=prompt)
        output_parts: list[str] = []
        tool_trace: list[dict[str, Any]] = []
        raw_messages: list[BaseMessage] = [user_message] if collect_messages else []
        start = time.monotonic()

        try:
            async with asyncio.timeout(timeout_seconds):
                async for event_type, chunk in self._agent.astream(
                    {"messages": [user_message]},
                    stream_mode=["messages", "updates"],
                    config=self._config,
                ):
                    await asyncio.sleep(0)  # 让出事件循环

                    if event_type == "messages":
                        # 流式 chunk — 我们不收集文本，从 updates 获取完整内容
                        pass

                    elif event_type == "updates":
                        self._process_update(
                            chunk, output_parts, tool_trace,
                            raw_messages if collect_messages else None,
                        )

        except asyncio.TimeoutError:
            elapsed = (time.monotonic() - start) * 1000
            logger.warning(
                "agent_bridge.timeout",
                prompt=prompt[:80],
                timeout_s=timeout_seconds,
            )
            return AgentBridgeResult(
                output="\n".join(output_parts),
                tool_trace=tool_trace,
                elapsed_ms=elapsed,
                timed_out=True,
                error=f"Timed out after {timeout_seconds}s",
                messages=raw_messages,
            )
        except Exception as e:
            elapsed = (time.monotonic() - start) * 1000
            logger.error("agent_bridge.error", error=str(e))
            return AgentBridgeResult(
                output="\n".join(output_parts),
                tool_trace=tool_trace,
                elapsed_ms=elapsed,
                timed_out=False,
                error=str(e),
                messages=raw_messages,
            )

        elapsed = (time.monotonic() - start) * 1000
        return AgentBridgeResult(
            output="\n".join(output_parts),
            tool_trace=tool_trace,
            elapsed_ms=elapsed,
            timed_out=False,
            messages=raw_messages,
        )

    @staticmethod
    def _process_update(
        chunk: dict[str, Any],
        output_parts: list[str],
        tool_trace: list[dict[str, Any]],
        raw_messages: list[BaseMessage] | None = None,
    ) -> None:
        """处理 astream updates 事件，提取输出和工具轨迹。

        Args:
            chunk: astream updates 事件数据
            output_parts: 文本输出收集列表
            tool_trace: 工具调用轨迹收集列表
            raw_messages: 原始 Message 对象收集列表（None 表示不收集）
        """
        if not isinstance(chunk, dict):
            return

        for _role, node_output in chunk.items():
            if node_output is None:
                continue
            messages = (
                node_output.get("messages", [])
                if isinstance(node_output, dict)
                else []
            )
            for message in messages:
                # 收集原始消息（用于 trajectory 评估）
                if raw_messages is not None and isinstance(message, BaseMessage):
                    raw_messages.append(message)

                if isinstance(message, AIMessage):
                    # --- 提取 reasoning/thinking 内容归入轨迹 ---

                    # Strategy 1: additional_kwargs["reasoning_content"]
                    #   (DeepSeek, Qwen 等模型)
                    reasoning = (
                        message.additional_kwargs.get("reasoning_content", "")
                        if hasattr(message, "additional_kwargs")
                        else ""
                    )
                    if reasoning:
                        tool_trace.append({
                            "type": "thinking",
                            "content": reasoning[:5000],
                        })

                    # Strategy 2: content 为 list 时过滤 thinking blocks
                    #   (Anthropic Claude 等模型)
                    if isinstance(message.content, list):
                        for block in message.content:
                            if isinstance(block, dict):
                                btype = block.get("type", "")
                                if btype == "thinking":
                                    tool_trace.append({
                                        "type": "thinking",
                                        "content": block.get("thinking", "")[:5000],
                                    })
                                elif btype == "text":
                                    output_parts.append(block.get("text", ""))

                    # --- 提取正常文本输出 ---
                    if isinstance(message.content, str) and message.content:
                        output_parts.append(message.content)

                    # --- 提取工具调用 ---
                    for tc in message.tool_calls:
                        tool_trace.append({
                            "type": "tool_call",
                            "tool_name": tc.get("name", "unknown"),
                            "args": tc.get("args", {}),
                            "tool_call_id": tc.get("id", ""),
                        })

                elif isinstance(message, ToolMessage):
                    # 匹配工具结果
                    content = message.content
                    if isinstance(content, str):
                        truncated = content[:2000]
                    else:
                        truncated = str(content)[:2000]
                    tool_trace.append({
                        "type": "tool_result",
                        "tool_call_id": message.tool_call_id,
                        "content": truncated,
                    })
