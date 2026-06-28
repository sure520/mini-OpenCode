"""Tool name mapping adapters for cross-framework trajectory evaluation.

将 SWE-agent / OpenHands 等外部框架的工具调用轨迹，
转换为 mini-OpenCode 工具名称，以便进行轨迹匹配评估。
"""

from evaluation.adapters.tool_mapper import ToolNameMapper, TrajectoryConverter

__all__ = [
    "ToolNameMapper",
    "TrajectoryConverter",
]
