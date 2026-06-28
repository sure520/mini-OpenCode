"""Tool name mapping adapter — SWE-agent / OpenHands → mini-OpenCode。

将外部框架（SWE-agent、OpenHands）的工具调用名称归一化为
mini-OpenCode 内部工具名，以便 agentevals trajectory match 评估器
能正确对比 Agent 实际调用的工具与参考轨迹中的工具。

支持两种 SWE-agent 格式：
1. **文本格式（v0.7 及更早版本）**：工具调用以 bash 命令形式嵌入 response
   - ``ls``, ``open``, ``edit``, ``create``, ``find_file``, ``python``, ``grep``, etc.
2. **函数调用格式（v1.0+）**：LLM 工具调用为 structured function calls
   - ``execute_bash`` / ``bash``, ``str_replace_editor`` (含子命令)

映射策略：
- 语义等价映射（如 ``open`` → ``read``）
- 命令委托（如 ``python`` → ``bash``，因为 mini-OpenCode 统一用 bash 执行命令）
- 可忽略的无操作映射（如 ``cd``, ``submit`` → None）
"""

from __future__ import annotations

from typing import Any

import structlog

logger = structlog.get_logger(__name__)

# ============================================================================
# 核心映射表
# ============================================================================

# SWE-agent 文本格式 Actions → mini-OpenCode 工具名
_TEXT_ACTION_MAP: dict[str, str | None] = {
    # 文件读取
    "open": "read",
    "cat": "read",
    "view": "read",
    "less": "read",
    # 文件创建/写入
    "create": "write",
    "touch": "write",
    # 文件编辑
    "edit": "edit",
    "sed": "edit",
    # 目录浏览
    "ls": "ls",
    "dir": "ls",
    "ll": "ls",
    # 文件搜索
    "find_file": "grep",
    "find": "grep",
    "grep": "grep",
    "rg": "grep",
    "ack": "grep",
    # 命令执行
    "python": "bash",
    "python3": "bash",
    "bash": "bash",
    "sh": "bash",
    "pip": "bash",
    "pip3": "bash",
    "npm": "bash",
    "node": "bash",
    "make": "bash",
    "cmake": "bash",
    "./": "bash",
    # 忽略（无等价操作）
    "cd": None,
    "pwd": None,
    "echo": None,
    "export": None,
    "submit": None,  # 结束标记
}

# SWE-agent 函数调用格式 tool name → mini-OpenCode
_FUNC_CALL_MAP: dict[str, str | None] = {
    "bash": "bash",
    "execute_bash": "bash",
    "str_replace_editor": "str_replace_editor",  # 需要进一步解析 subcommand
    "submit": None,
}

# str_replace_editor 子命令 → mini-OpenCode
_STR_REPLACE_SUBCOMMANDS: dict[str, str | None] = {
    "view": "read",
    "create": "write",
    "str_replace": "edit",
    "insert": "edit",
    "undo_edit": None,  # 无等价操作
}

# 反向映射：mini-OpenCode → SWE-agent（用于双向查找）
_MINI_TO_SWE: dict[str, str] = {v: k for k, v in _TEXT_ACTION_MAP.items() if v is not None}
_MINI_TO_SWE.update({v: k for k, v in _FUNC_CALL_MAP.items() if v is not None})


class ToolNameMapper:
    """SWE-agent / OpenHands 工具名 → mini-OpenCode 工具名的双向映射器。

    用法::

        mapper = ToolNameMapper()
        assert mapper.map_to_mini("open") == "read"
        assert mapper.map_to_mini("execute_bash") == "bash"
        assert mapper.map_to_mini("cd") is None   # 忽略
    """

    # ── 正向映射 ─────────────────────────────────────────

    @staticmethod
    def map_to_mini(
        swe_tool_name: str,
        args: dict[str, Any] | None = None,
    ) -> str | None:
        """将 SWE-agent 工具名映射为 mini-OpenCode 工具名。

        Args:
            swe_tool_name: SWE-agent 工具名或 bash action
            args: 工具调用参数（用于解析 str_replace_editor 子命令）

        Returns:
            mini-OpenCode 工具名，或 None 表示应忽略
        """
        # 1. 检查文本格式 actions（如 "ls", "open", "python"）
        if swe_tool_name in _TEXT_ACTION_MAP:
            return _TEXT_ACTION_MAP[swe_tool_name]

        # 2. 检查函数调用格式（如 "execute_bash", "str_replace_editor"）
        if swe_tool_name in _FUNC_CALL_MAP:
            mapped = _FUNC_CALL_MAP[swe_tool_name]
            if mapped == "str_replace_editor":
                return ToolNameMapper._resolve_str_replace(args)
            return mapped

        # 3. 模糊匹配：提取命令的第一个词
        cmd = swe_tool_name.strip().split()[0] if swe_tool_name else ""
        if cmd in _TEXT_ACTION_MAP:
            return _TEXT_ACTION_MAP[cmd]

        # 4. 未知工具 → 保持原名（让 agentevals 自行处理）
        logger.debug(
            "tool_mapper.unknown_tool",
            swe_tool=swe_tool_name,
            args_keys=list(args.keys()) if args else [],
        )
        return swe_tool_name

    @staticmethod
    def _resolve_str_replace(args: dict[str, Any] | None) -> str | None:
        """解析 str_replace_editor 的 command 子命令。

        SWE-agent 的 str_replace_editor 工具格式::

            {"command": "view", "path": "/path/to/file"}
            {"command": "create", "path": "/path/to/file", "file_text": "..."}
            {"command": "str_replace", "path": "...", "old_str": "...", "new_str": "..."}
            {"command": "insert", "path": "...", "insert_line": N, "new_str": "..."}
        """
        if not args:
            return None
        command = args.get("command", "")
        if not command:
            return None
        return _STR_REPLACE_SUBCOMMANDS.get(command)

    # ── 反向映射 ─────────────────────────────────────────

    @staticmethod
    def map_from_mini(mini_tool_name: str) -> str:
        """将 mini-OpenCode 工具名反向映射为 SWE-agent 工具名。

        用于生成 SWE-agent 格式的参考轨迹。

        Args:
            mini_tool_name: mini-OpenCode 工具名

        Returns:
            SWE-agent 工具名（使用文本格式 action 名）
        """
        return _MINI_TO_SWE.get(mini_tool_name, mini_tool_name)

    # ── 批量映射 ─────────────────────────────────────────

    @staticmethod
    def map_trace_to_mini(
        swe_trace: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        """将 SWE-agent 工具调用轨迹批量映射为 mini-OpenCode 格式。

        Args:
            swe_trace: SWE-agent 轨迹条目列表，每项包含 ``tool_name`` / ``name`` / ``action``

        Returns:
            mini-OpenCode 格式的工具轨迹列表，每项含 ``tool_name``, ``args``
        """
        mapped: list[dict[str, Any]] = []
        for step in swe_trace:
            # 提取工具名：支持多种键名
            tool_name = (
                step.get("tool_name")
                or step.get("name")
                or step.get("action", "")
            )
            args = step.get("args") or step.get("arguments") or {}

            mapped_name = ToolNameMapper.map_to_mini(str(tool_name), args)
            if mapped_name is None:
                continue  # 忽略 cd, submit 等

            mapped.append({
                "tool_name": mapped_name,
                "args": args if isinstance(args, dict) else {},
            })

        return mapped


# ============================================================================
# 轨迹转换器
# ============================================================================


class TrajectoryConverter:
    """将第三方框架的完整轨迹转换为 mini-OpenCode 评测格式。

    支持:
    - SWE-agent .traj JSON 文件
    - HuggingFace SWE-smith-trajectories 数据集条目
    - OpenHands 轨迹格式

    用法::

        converter = TrajectoryConverter()
        reference_outputs = converter.convert(swe_traj_dict)
        # 结果可直接作为 agentevals trajectory match 的 reference_outputs
    """

    @staticmethod
    def convert_from_swe_agent_traj(
        traj_data: dict[str, Any],
    ) -> dict[str, Any]:
        """从 SWE-agent .traj 文件格式转换。

        SWE-agent 轨迹格式::

            {
                "environment": "swe_main",
                "trajectory": [
                    {
                        "action": "ls -F\\n",
                        "observation": "...",
                        "response": "...",
                        "thought": "...",
                        "state": "..."
                    },
                    ...
                ]
            }

        Returns:
            mini-OpenCode 兼容的 reference_outputs dict:
            ``{"tool_trace": [...], "messages": [...]}``
        """
        trajectory = traj_data.get("trajectory", [])
        mapped_trace: list[dict[str, Any]] = []
        messages: list[dict[str, Any]] = []

        for step in trajectory:
            action = step.get("action", "").strip()
            if not action:
                continue

            # 提取 action 的命令部分（去掉换行符和参数中的具体值）
            cmd = action.split()[0] if action else ""
            mapped_name = ToolNameMapper.map_to_mini(cmd)

            if mapped_name is not None:
                mapped_trace.append({
                    "type": "tool_call",
                    "tool_name": mapped_name,
                    "args": TrajectoryConverter._infer_args(action, mapped_name),
                })

            # 构建消息（用于 trajectory judge）
            messages.append({
                "role": "assistant",
                "content": step.get("response", ""),
                "tool_calls": [{"name": mapped_name, "args": {}}]
                if mapped_name else [],
            })

        return {
            "tool_trace": mapped_trace,
            "messages": messages,
        }

    @staticmethod
    def convert_from_hf_dataset(
        hf_row: dict[str, Any],
    ) -> dict[str, Any] | None:
        """从 HuggingFace SWE-smith-trajectories 数据集条目转换。

        数据集字段（tool split）：
        - ``messages``: JSON 字符串，序列化的消息列表
        - ``instance_id``: str
        - ``resolved``: bool
        - ``model``: str  (生成模型)
        - ``traj_id``: str
        - ``patch``: str  (生成的补丁)

        Returns:
            mini-OpenCode 兼容的 reference_outputs，转换失败返回 None
        """
        import json

        source_messages_raw = hf_row.get("messages", [])
        if not source_messages_raw:
            logger.warning("trajectory_converter.no_messages", row_keys=list(hf_row.keys()))
            return None

        # messages 可能是 JSON 字符串（HF dataset 序列化），需要先解析
        if isinstance(source_messages_raw, str):
            try:
                source_messages = json.loads(source_messages_raw)
            except json.JSONDecodeError as e:
                logger.warning("trajectory_converter.json_parse_failed", error=str(e))
                return None
        else:
            source_messages = source_messages_raw

        if not isinstance(source_messages, list):
            logger.warning(
                "trajectory_converter.unexpected_messages_type",
                type=type(source_messages).__name__,
            )
            return None

        mapped_trace: list[dict[str, Any]] = []
        mapped_messages: list[dict[str, Any]] = []

        for msg in source_messages:
            if not isinstance(msg, dict):
                continue

            role = msg.get("role", "")
            content = msg.get("content", "")
            # content 可能是 list[dict]（多模态格式），提取文本
            if isinstance(content, list):
                text_parts = []
                for block in content:
                    if isinstance(block, dict) and block.get("type") == "text":
                        text_parts.append(block.get("text", ""))
                content = "\n".join(text_parts)

            mapped_msg: dict[str, Any] = {"role": role, "content": content}

            # 处理 assistant 消息中的 tool_calls
            tool_calls = msg.get("tool_calls", [])
            if isinstance(tool_calls, str):
                try:
                    tool_calls = json.loads(tool_calls)
                except json.JSONDecodeError:
                    tool_calls = []
            if not isinstance(tool_calls, list):
                tool_calls = []

            mapped_tool_calls = []
            for tc in tool_calls:
                if not isinstance(tc, dict):
                    continue
                fn = tc.get("function", tc)
                if isinstance(fn, str):
                    try:
                        fn = json.loads(fn)
                    except json.JSONDecodeError:
                        continue
                if not isinstance(fn, dict):
                    continue
                fn_name = fn.get("name", "")
                fn_args = fn.get("arguments", {})
                if isinstance(fn_args, str):
                    try:
                        fn_args = json.loads(fn_args)
                    except json.JSONDecodeError:
                        fn_args = {}

                mapped_name = ToolNameMapper.map_to_mini(fn_name, fn_args)
                if mapped_name is not None:
                    mapped_tool_calls.append({
                        "name": mapped_name,
                        "args": fn_args if isinstance(fn_args, dict) else {},
                    })
                    mapped_trace.append({
                        "type": "tool_call",
                        "tool_name": mapped_name,
                        "args": fn_args if isinstance(fn_args, dict) else {},
                    })

            mapped_msg["tool_calls"] = mapped_tool_calls
            mapped_messages.append(mapped_msg)

        return {
            "tool_trace": mapped_trace,
            "messages": mapped_messages,
            "instance_id": hf_row.get("instance_id", ""),
            "resolved": hf_row.get("resolved", False),
        }

    @staticmethod
    def convert(
        traj_data: dict[str, Any],
        source_format: str = "auto",
    ) -> dict[str, Any] | None:
        """智能转换：自动检测轨迹格式并转换。

        Args:
            traj_data: 原始轨迹数据
            source_format: 显式指定格式 (``"swe_agent"``, ``"hf_dataset"``, ``"auto"``)

        Returns:
            mini-OpenCode 兼容的 reference_outputs
        """
        if source_format == "swe_agent":
            return TrajectoryConverter.convert_from_swe_agent_traj(traj_data)
        if source_format == "hf_dataset":
            return TrajectoryConverter.convert_from_hf_dataset(traj_data)

        # 自动检测
        if "trajectory" in traj_data:
            return TrajectoryConverter.convert_from_swe_agent_traj(traj_data)
        if "messages" in traj_data:
            return TrajectoryConverter.convert_from_hf_dataset(traj_data)

        logger.warning(
            "trajectory_converter.unknown_format",
            keys=list(traj_data.keys()),
        )
        return None

    @staticmethod
    def _infer_args(action: str, mapped_name: str) -> dict[str, Any]:
        """从 SWE-agent text action 推断工具参数。

        Args:
            action: 原始 action 字符串（如 ``"open setup.py\\n"``）
            mapped_name: 映射后的 mini-OpenCode 工具名

        Returns:
            推断的工具参数字典
        """
        parts = action.strip().split()
        cmd = parts[0] if parts else ""

        if mapped_name in ("read", "write", "edit"):
            # 提取文件路径
            if len(parts) > 1:
                return {"path": parts[1]}
            return {}
        if mapped_name == "ls":
            if len(parts) > 1:
                return {"path": parts[1]}
            return {"path": "."}
        if mapped_name == "grep":
            if len(parts) >= 3:
                return {"pattern": parts[1], "path": parts[2]}
            return {}
        if mapped_name == "bash":
            return {"command": action.strip()}

        return {}
