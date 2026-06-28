"""TrajectoryAnalyzer — 从 Agent 工具调用轨迹中提取执行指标。

分析维度:
1. 工具使用统计 (tool_calls_count, unique_tools, tool_breakdown)
2. 文件探索深度 (files_read, files_modified, unique_files)
3. 修改规模 (lines_added, lines_removed, files_changed)
4. 执行效率 (elapsed_ms, tool_calls_per_minute)
5. 探索-修改比例 (exploration_ratio, modification_ratio)
6. 推理质量指标 (reasoning_tokens, thinking_steps)

依赖:
    - evaluation.swe_bench.models
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

import structlog

logger = structlog.get_logger(__name__)


@dataclass
class TrajectoryMetrics:
    """Agent 执行轨迹的量化指标。"""

    # 工具使用
    tool_calls_count: int = 0
    unique_tools: list[str] = field(default_factory=list)
    tool_breakdown: dict[str, int] = field(default_factory=dict)

    # 文件操作
    files_read: list[str] = field(default_factory=list)
    files_modified: list[str] = field(default_factory=list)
    unique_files: list[str] = field(default_factory=list)

    # 修改规模 (从 git diff 提取)
    lines_added: int = 0
    lines_removed: int = 0
    files_changed: int = 0

    # 执行效率
    elapsed_ms: float = 0.0
    tool_calls_per_minute: float = 0.0

    # 探索-修改比例
    exploration_ratio: float = 0.0  # 读取/探索类工具占比
    modification_ratio: float = 0.0  # 修改类工具占比

    # 推理质量
    reasoning_tokens: int = 0
    thinking_steps: int = 0

    def to_dict(self) -> dict[str, Any]:
        """转换为字典以便序列化。"""
        return {
            "tool_calls_count": self.tool_calls_count,
            "unique_tools": self.unique_tools,
            "tool_breakdown": self.tool_breakdown,
            "files_read": self.files_read,
            "files_modified": self.files_modified,
            "unique_files": self.unique_files,
            "lines_added": self.lines_added,
            "lines_removed": self.lines_removed,
            "files_changed": self.files_changed,
            "elapsed_ms": self.elapsed_ms,
            "tool_calls_per_minute": self.tool_calls_per_minute,
            "exploration_ratio": self.exploration_ratio,
            "modification_ratio": self.modification_ratio,
            "reasoning_tokens": self.reasoning_tokens,
            "thinking_steps": self.thinking_steps,
        }


class TrajectoryAnalyzer:
    """从 Agent 工具调用轨迹中提取执行指标。"""

    # 工具分类
    EXPLORATION_TOOLS = {"read", "grep", "ls", "tree", "find", "cat"}
    MODIFICATION_TOOLS = {"write", "edit", "patch"}
    EXECUTION_TOOLS = {"bash", "shell", "terminal"}

    def __init__(self) -> None:
        """初始化轨迹分析器。"""
        pass

    def analyze(
        self,
        tool_trace: list[dict[str, Any]],
        agent_output: str = "",
        elapsed_ms: float = 0.0,
        git_diff: str = "",
    ) -> TrajectoryMetrics:
        """分析工具调用轨迹并提取指标。

        Args:
            tool_trace: Agent 工具调用轨迹列表
            agent_output: Agent 生成的文本输出
            elapsed_ms: 总执行时间（毫秒）
            git_diff: Agent 产生的 git diff（用于计算修改规模）

        Returns:
            TrajectoryMetrics 包含所有提取的指标
        """
        if not tool_trace:
            logger.debug("trajectory_analyzer.empty_trace")
            return TrajectoryMetrics(elapsed_ms=elapsed_ms)

        # 1. 工具使用统计
        tool_counts: dict[str, int] = {}
        unique_tools_set: set[str] = set()

        for call in tool_trace:
            tool_name = call.get("tool_name", "unknown")
            tool_counts[tool_name] = tool_counts.get(tool_name, 0) + 1
            unique_tools_set.add(tool_name)

        total_calls = sum(tool_counts.values())

        # 2. 文件操作追踪
        files_read: list[str] = []
        files_modified: list[str] = []
        unique_files_set: set[str] = set()

        for call in tool_trace:
            tool_name = call.get("tool_name", "")
            args = call.get("args", {})

            # 从工具参数中提取文件路径
            file_path = self._extract_file_path(tool_name, args)
            if file_path:
                unique_files_set.add(file_path)
                if tool_name in self.EXPLORATION_TOOLS:
                    files_read.append(file_path)
                elif tool_name in self.MODIFICATION_TOOLS:
                    files_modified.append(file_path)

        # 3. 修改规模（从 git diff 提取）
        lines_added, lines_removed, files_changed = self._parse_git_diff(git_diff)

        # 4. 执行效率
        elapsed_minutes = elapsed_ms / 60000.0 if elapsed_ms > 0 else 1.0
        calls_per_minute = total_calls / elapsed_minutes if elapsed_minutes > 0 else 0.0

        # 5. 探索-修改比例
        exploration_calls = sum(
            tool_counts.get(t, 0) for t in self.EXPLORATION_TOOLS
        )
        modification_calls = sum(
            tool_counts.get(t, 0) for t in self.MODIFICATION_TOOLS
        )

        exploration_ratio = exploration_calls / total_calls if total_calls > 0 else 0.0
        modification_ratio = modification_calls / total_calls if total_calls > 0 else 0.0

        # 6. 推理质量（从输出文本估算）
        reasoning_tokens = len(agent_output.split()) if agent_output else 0
        thinking_steps = self._count_thinking_steps(agent_output)

        metrics = TrajectoryMetrics(
            tool_calls_count=total_calls,
            unique_tools=sorted(unique_tools_set),
            tool_breakdown=tool_counts,
            files_read=files_read[:50],  # 限制长度
            files_modified=files_modified[:50],
            unique_files=sorted(unique_files_set)[:50],
            lines_added=lines_added,
            lines_removed=lines_removed,
            files_changed=files_changed,
            elapsed_ms=elapsed_ms,
            tool_calls_per_minute=round(calls_per_minute, 2),
            exploration_ratio=round(exploration_ratio, 3),
            modification_ratio=round(modification_ratio, 3),
            reasoning_tokens=reasoning_tokens,
            thinking_steps=thinking_steps,
        )

        logger.info(
            "trajectory_analyzer.analyzed",
            tool_calls=total_calls,
            unique_tools=len(unique_tools_set),
            files_read=len(files_read),
            files_modified=len(files_modified),
            lines_changed=f"+{lines_added}/-{lines_removed}",
            exploration_ratio=round(exploration_ratio, 3),
        )

        return metrics

    def _extract_file_path(self, tool_name: str, args: dict[str, Any]) -> str | None:
        """从工具参数中提取文件路径。"""
        # 常见的文件路径参数名
        path_keys = ["path", "file", "filepath", "file_path"]
        for key in path_keys:
            if key in args:
                return str(args[key])

        # 特殊处理 bash 命令
        if tool_name in self.EXECUTION_TOOLS:
            command = args.get("command", "")
            # 尝试从命令中提取文件名（简单正则）
            # 匹配常见的文件操作命令
            patterns = [
                r"(?:cat|head|tail|less|more)\s+([\w\-./]+)",
                r"(?:read|write|edit|patch)\s+([\w\-./]+)",
            ]
            for pattern in patterns:
                match = re.search(pattern, command)
                if match:
                    return match.group(1)

        return None

    def _parse_git_diff(self, git_diff: str) -> tuple[int, int, int]:
        """从 git diff 输出中解析修改统计。

        Returns:
            (lines_added, lines_removed, files_changed)
        """
        if not git_diff:
            return 0, 0, 0

        lines_added = 0
        lines_removed = 0
        files_changed = 0

        for line in git_diff.split("\n"):
            if line.startswith("+++") or line.startswith("---"):
                continue
            elif line.startswith("+"):
                lines_added += 1
            elif line.startswith("-"):
                lines_removed += 1
            elif line.startswith("diff --git"):
                files_changed += 1

        return lines_added, lines_removed, files_changed

    def _count_thinking_steps(self, agent_output: str) -> int:
        """从 Agent 输出中估算推理步骤数。

        通过检测常见的推理模式标记（如 "Step", "First", "Next", "Finally" 等）
        来估算 Agent 的思考步骤数。
        """
        if not agent_output:
            return 0

        # 常见的推理步骤标记
        step_patterns = [
            r"(?:^|\n)\s*(?:Step|步骤)\s*\d+",
            r"(?:^|\n)\s*(?:First|Second|Third|Next|Then|Finally|首先|其次|然后|最后)",
            r"(?:^|\n)\s*\d+\.\s+",  # 数字列表
            r"(?:^|\n)\s*(?:I'll|Let me|Now|接下来|现在)",
        ]

        count = 0
        for pattern in step_patterns:
            matches = re.findall(pattern, agent_output, re.IGNORECASE)
            count += len(matches)

        return count
