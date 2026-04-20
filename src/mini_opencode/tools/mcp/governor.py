"""MCP工具安全治理器 - 核心安全控制逻辑。

This module provides:
1. Tool call interception and validation
2. Permission checking and enforcement
3. Rate limiting
4. Risk assessment and approval workflow
"""

from __future__ import annotations

import time
from collections import defaultdict
from typing import Any

import structlog

from .audit_logger import AuditLogger
from .security_policy import (
    RiskLevel,
    ToolPermission,
    ToolSecurityPolicy,
    create_default_policy,
)

logger = structlog.get_logger()


class RateLimiter:
    """令牌桶速率限制器。

    限制工具调用频率,防止滥用。
    """

    def __init__(self, max_calls: int, time_window: int = 60) -> None:
        """初始化速率限制器。

        Args:
            max_calls: 时间窗口内最大调用次数
            time_window: 时间窗口(秒)
        """
        self.max_calls = max_calls
        self.time_window = time_window
        self.calls: list[float] = []

    def allow_call(self) -> bool:
        """检查是否允许调用。

        Returns:
            是否允许调用
        """
        now = time.time()

        # 清理过期记录
        self.calls = [
            t for t in self.calls if now - t < self.time_window
        ]

        if len(self.calls) >= self.max_calls:
            return False

        self.calls.append(now)
        return True


class SecurityGovernor:
    """MCP工具安全治理器。

    负责:
    1. 工具权限验证
    2. 高风险操作阻断
    3. 速率限制
    4. 审计日志记录
    5. 违规统计

    Attributes:
        policies: 工具安全策略映射
        audit_logger: 审计日志器
        rate_limiters: 每个工具的速率限制器
        violation_count: 违规计数
    """

    def __init__(
        self,
        audit_log_dir: str = ".logs/mcp_audit",
        custom_policies: list[ToolSecurityPolicy] | None = None,
    ) -> None:
        """初始化安全治理器。

        Args:
            audit_log_dir: 审计日志目录
            custom_policies: 自定义安全策略(覆盖默认策略)
        """
        self.policies: dict[str, ToolSecurityPolicy] = {}
        self.audit_logger = AuditLogger(log_dir=audit_log_dir)
        self.rate_limiters: dict[str, RateLimiter] = {}
        self.violation_count = 0

        # 加载自定义策略
        if custom_policies:
            for policy in custom_policies:
                self.policies[policy.tool_name] = policy

        logger.info(
            "mcp_governor.initialized",
            policy_count=len(self.policies),
            audit_dir=audit_log_dir,
        )

    def register_tool(
        self,
        tool_name: str,
        policy: ToolSecurityPolicy | None = None,
    ) -> None:
        """注册工具及其安全策略。

        Args:
            tool_name: 工具名称
            policy: 安全策略(如果为None则使用默认策略)
        """
        if policy is None:
            policy = create_default_policy(tool_name)

        self.policies[tool_name] = policy

        # 创建速率限制器
        if policy.max_calls_per_minute:
            self.rate_limiters[tool_name] = RateLimiter(
                max_calls=policy.max_calls_per_minute,
                time_window=60,
            )

        logger.debug(
            "mcp_governor.tool_registered",
            tool=tool_name,
            permission=policy.permission.value,
            risk=policy.risk_level.value,
        )

    def validate_call(
        self,
        tool_name: str,
        args: dict[str, Any],
        user_id: str = "default",
        session_id: str = "",
    ) -> tuple[bool, str | None]:
        """验证工具调用是否允许执行。

        检查顺序:
        1. 工具是否已注册
        2. 速率限制
        3. 参数验证(阻断模式)
        4. 风险等级审批

        Args:
            tool_name: 工具名称
            args: 调用参数
            user_id: 用户ID
            session_id: 会话ID

        Returns:
            (是否允许, 阻断原因)
        """
        # 获取策略
        policy = self.policies.get(tool_name)
        if policy is None:
            # 未注册工具使用默认策略
            policy = create_default_policy(tool_name)
            self.register_tool(tool_name, policy)

        # 1. 检查速率限制
        if tool_name in self.rate_limiters:
            if not self.rate_limiters[tool_name].allow_call():
                reason = f"超出速率限制: {policy.max_calls_per_minute}次/分钟"
                self._log_violation(tool_name, args, reason, user_id, session_id)
                return False, reason

        # 2. 验证参数
        allowed, block_reason = policy.validate_args(args)
        if not allowed:
            self._log_violation(
                tool_name, args, block_reason, user_id, session_id
            )
            return False, block_reason

        # 3. 检查是否需要审批(高风险操作)
        if policy.requires_approval:
            reason = f"高风险操作需要人工审批: {policy.risk_level.value}"
            self._log_violation(
                tool_name, args, reason, user_id, session_id, "pending_approval"
            )
            return False, reason

        return True, None

    def log_execution(
        self,
        tool_name: str,
        args: dict[str, Any],
        success: bool,
        duration_ms: int = 0,
        user_id: str = "default",
        session_id: str = "",
    ) -> None:
        """记录工具执行结果。

        Args:
            tool_name: 工具名称
            args: 调用参数
            success: 是否执行成功
            duration_ms: 执行耗时
            user_id: 用户ID
            session_id: 会话ID
        """
        policy = self.policies.get(tool_name)
        risk_level = policy.risk_level.value if policy else "low"

        result = "success" if success else "failure"

        self.audit_logger.log_call(
            tool_name=tool_name,
            args=args,
            result=result,
            user_id=user_id,
            session_id=session_id,
            risk_level=risk_level,
        )

    def _log_violation(
        self,
        tool_name: str,
        args: dict[str, Any],
        reason: str | None,
        user_id: str = "default",
        session_id: str = "",
        result: str = "blocked",
    ) -> None:
        """记录安全违规。

        Args:
            tool_name: 工具名称
            args: 调用参数
            reason: 违规原因
            user_id: 用户ID
            session_id: 会话ID
            result: 结果类型
        """
        policy = self.policies.get(tool_name)
        risk_level = policy.risk_level.value if policy else "low"

        self.audit_logger.log_call(
            tool_name=tool_name,
            args=args,
            result=result,
            user_id=user_id,
            session_id=session_id,
            risk_level=risk_level,
            blocked_reason=reason,
        )

        self.violation_count += 1

        logger.warning(
            "mcp_governor.violation_detected",
            tool=tool_name,
            reason=reason,
            risk_level=risk_level,
            total_violations=self.violation_count,
        )

    def get_security_stats(self, hours: int = 24) -> dict[str, Any]:
        """获取安全统计信息。

        Args:
            hours: 统计最近N小时的数据

        Returns:
            统计信息字典
        """
        audit_stats = self.audit_logger.get_stats(hours=hours)

        return {
            **audit_stats,
            "total_violations": self.violation_count,
            "registered_tools": len(self.policies),
            "rate_limited_tools": len(self.rate_limiters),
        }

    def get_recent_violations(self, limit: int = 10) -> list[dict[str, Any]]:
        """获取最近的违规记录。

        Args:
            limit: 返回记录数量限制

        Returns:
            违规记录列表
        """
        return self.audit_logger.get_recent_violations(limit=limit)

    def override_policy(
        self,
        tool_name: str,
        policy: ToolSecurityPolicy,
    ) -> None:
        """覆盖工具的安全策略。

        Args:
            tool_name: 工具名称
            policy: 新安全策略
        """
        old_policy = self.policies.get(tool_name)
        self.policies[tool_name] = policy

        logger.info(
            "mcp_governor.policy_overridden",
            tool=tool_name,
            old_permission=old_policy.permission.value if old_policy else "none",
            new_permission=policy.permission.value,
        )

    def export_policies(self) -> list[dict[str, Any]]:
        """导出所有安全策略。

        Returns:
            策略列表
        """
        return [policy.to_dict() for policy in self.policies.values()]

    def import_policies(self, policies: list[dict[str, Any]]) -> None:
        """导入安全策略。

        Args:
            policies: 策略字典列表
        """
        for policy_dict in policies:
            try:
                policy = ToolSecurityPolicy.from_dict(policy_dict)
                self.register_tool(policy.tool_name, policy)
            except Exception as e:
                logger.error(
                    "mcp_governor.policy_import_failed",
                    policy=policy_dict,
                    error=str(e),
                )
