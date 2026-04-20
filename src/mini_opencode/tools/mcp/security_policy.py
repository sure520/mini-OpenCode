"""MCP工具权限分类和安全策略定义。

This module defines:
1. Tool permission levels (READ, WRITE, EXECUTE, ADMIN)
2. Risk classification for tool operations
3. Default security policies for common dangerous operations
"""

from __future__ import annotations

import re
from enum import Enum
from typing import Any

import structlog

logger = structlog.get_logger()


class ToolPermission(Enum):
    """工具权限级别 - 按风险递增排序。"""

    READ = "read"  # 只读操作,无副作用
    WRITE = "write"  # 写入操作,可能修改数据
    EXECUTE = "execute"  # 执行操作,可能运行命令
    ADMIN = "admin"  # 管理操作,高风险系统级操作


class RiskLevel(Enum):
    """操作风险等级。"""

    LOW = "low"  # 低风险,可自动执行
    MEDIUM = "medium"  # 中风险,需要审计
    HIGH = "high"  # 高风险,需要审批
    CRITICAL = "critical"  # 严重风险,默认阻断


# 默认高风险操作模式匹配规则
DEFAULT_HIGH_RISK_PATTERNS = {
    # 文件系统破坏操作
    RiskLevel.CRITICAL: [
        r"rm\s+-rf\s+/",  # 删除根目录
        r"rm\s+-rf\s+\*",  # 删除所有文件
        r"format\s+",  # 格式化磁盘
        r"dd\s+if=",  # 直接磁盘写入
        r"mkfs\.",  # 创建文件系统
    ],
    RiskLevel.HIGH: [
        r"rm\s+",  # 删除文件
        r"chmod\s+[0-7]*777",  # 设置全权限
        r"chown\s+",  # 更改文件所有者
        r"sudo\s+",  # 提权操作
        r"passwd\s+",  # 修改密码
    ],
    RiskLevel.MEDIUM: [
        r"mv\s+",  # 移动/重命名文件
        r"cp\s+",  # 复制文件
        r"mkdir\s+",  # 创建目录
        r"touch\s+",  # 创建空文件
    ],
}


# 按工具名称的默认权限映射
DEFAULT_TOOL_PERMISSIONS: dict[str, ToolPermission] = {
    # 读取类工具
    "read_file": ToolPermission.READ,
    "list_directory": ToolPermission.READ,
    "search_files": ToolPermission.READ,
    "grep": ToolPermission.READ,
    "get_file_info": ToolPermission.READ,
    # 写入类工具
    "write_file": ToolPermission.WRITE,
    "edit_file": ToolPermission.WRITE,
    "create_file": ToolPermission.WRITE,
    "delete_file": ToolPermission.WRITE,
    # 执行类工具
    "run_command": ToolPermission.EXECUTE,
    "execute_script": ToolPermission.EXECUTE,
    "bash": ToolPermission.EXECUTE,
    "shell": ToolPermission.EXECUTE,
    # 管理类工具
    "install_package": ToolPermission.ADMIN,
    "configure_system": ToolPermission.ADMIN,
    "manage_users": ToolPermission.ADMIN,
}


class ToolSecurityPolicy:
    """单个工具的安全策略配置。

    Attributes:
        tool_name: 工具名称
        permission: 所需权限级别
        risk_level: 风险等级
        requires_approval: 是否需要人工审批
        allowed_args: 允许的参数模式(正则表达式)
        blocked_args: 阻断的参数模式(正则表达式)
        max_calls_per_minute: 每分钟最大调用次数(限速)
    """

    def __init__(
        self,
        tool_name: str,
        permission: ToolPermission = ToolPermission.READ,
        risk_level: RiskLevel = RiskLevel.LOW,
        requires_approval: bool = False,
        allowed_args: list[str] | None = None,
        blocked_args: list[str] | None = None,
        max_calls_per_minute: int | None = None,
    ) -> None:
        """初始化安全策略。

        Args:
            tool_name: 工具名称
            permission: 所需权限级别
            risk_level: 风险等级
            requires_approval: 是否需要人工审批
            allowed_args: 允许的参数模式列表
            blocked_args: 阻断的参数模式列表
            max_calls_per_minute: 每分钟最大调用次数
        """
        self.tool_name = tool_name
        self.permission = permission
        self.risk_level = risk_level
        self.requires_approval = requires_approval
        self.allowed_args = allowed_args or []
        self.blocked_args = blocked_args or []
        self.max_calls_per_minute = max_calls_per_minute

    def validate_args(self, args: dict[str, Any]) -> tuple[bool, str | None]:
        """验证工具调用参数是否符合安全策略。

        Args:
            args: 工具调用参数

        Returns:
            (是否允许, 阻断原因)
        """
        # 检查阻断模式
        args_str = str(args)
        for pattern in self.blocked_args:
            if re.search(pattern, args_str, re.IGNORECASE):
                reason = f"参数匹配阻断模式: {pattern}"
                logger.warning(
                    "mcp_security.args_blocked",
                    tool=self.tool_name,
                    pattern=pattern,
                    reason=reason,
                )
                return False, reason

        # 检查允许模式(如果配置了)
        if self.allowed_args:
            matched = any(
                re.search(pattern, args_str, re.IGNORECASE)
                for pattern in self.allowed_args
            )
            if not matched:
                reason = "参数不在允许列表中"
                logger.warning(
                    "mcp_security.args_not_allowed",
                    tool=self.tool_name,
                    reason=reason,
                )
                return False, reason

        return True, None

    def to_dict(self) -> dict[str, Any]:
        """转换为字典格式。"""
        return {
            "tool_name": self.tool_name,
            "permission": self.permission.value,
            "risk_level": self.risk_level.value,
            "requires_approval": self.requires_approval,
            "allowed_args": self.allowed_args,
            "blocked_args": self.blocked_args,
            "max_calls_per_minute": self.max_calls_per_minute,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ToolSecurityPolicy":
        """从字典创建策略。"""
        return cls(
            tool_name=data["tool_name"],
            permission=ToolPermission(data.get("permission", "read")),
            risk_level=RiskLevel(data.get("risk_level", "low")),
            requires_approval=data.get("requires_approval", False),
            allowed_args=data.get("allowed_args", []),
            blocked_args=data.get("blocked_args", []),
            max_calls_per_minute=data.get("max_calls_per_minute"),
        )


def create_default_policy(tool_name: str) -> ToolSecurityPolicy:
    """为工具创建默认安全策略。

    Args:
        tool_name: 工具名称

    Returns:
        默认安全策略
    """
    # 根据工具名称确定权限
    permission = DEFAULT_TOOL_PERMISSIONS.get(tool_name, ToolPermission.READ)

    # 根据权限确定风险等级
    risk_map = {
        ToolPermission.READ: RiskLevel.LOW,
        ToolPermission.WRITE: RiskLevel.MEDIUM,
        ToolPermission.EXECUTE: RiskLevel.HIGH,
        ToolPermission.ADMIN: RiskLevel.CRITICAL,
    }
    risk_level = risk_map.get(permission, RiskLevel.LOW)

    # 高风险工具需要审批
    requires_approval = risk_level in (RiskLevel.HIGH, RiskLevel.CRITICAL)

    # 为执行类工具添加参数阻断
    blocked_args = []
    if permission == ToolPermission.EXECUTE:
        for pattern_list in DEFAULT_HIGH_RISK_PATTERNS.values():
            blocked_args.extend(pattern_list)

    return ToolSecurityPolicy(
        tool_name=tool_name,
        permission=permission,
        risk_level=risk_level,
        requires_approval=requires_approval,
        blocked_args=blocked_args,
    )
