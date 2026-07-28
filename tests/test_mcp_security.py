"""MCP工具安全治理机制单元测试。

This module tests:
1. Security policy creation and validation
2. Rate limiting functionality
3. Security governor validation logic
4. Audit logging
5. Integration with MCPToolManager
"""

import pytest
import tempfile
import time
from pathlib import Path
from unittest.mock import MagicMock, patch

from mini_opencode.tools.mcp.security_policy import (
    ToolPermission,
    RiskLevel,
    ToolSecurityPolicy,
    create_default_policy,
)
from mini_opencode.tools.mcp.governor import SecurityGovernor, RateLimiter
from mini_opencode.tools.mcp.audit_logger import AuditLogger, AuditLogEntry


# ==================== Security Policy Tests ====================


class TestToolSecurityPolicy:
    """测试工具安全策略。"""

    def test_create_policy(self):
        """测试创建安全策略。"""
        policy = ToolSecurityPolicy(
            tool_name="test_tool",
            permission=ToolPermission.READ,
            risk_level=RiskLevel.LOW,
        )

        assert policy.tool_name == "test_tool"
        assert policy.permission == ToolPermission.READ
        assert policy.risk_level == RiskLevel.LOW
        assert policy.requires_approval is False

    def test_validate_args_blocked(self):
        """测试参数阻断。"""
        policy = ToolSecurityPolicy(
            tool_name="bash",
            permission=ToolPermission.EXECUTE,
            risk_level=RiskLevel.HIGH,
            blocked_args=["rm -rf /", "dangerous_command"],
        )

        # 阻断的参数
        allowed, reason = policy.validate_args({"command": "rm -rf /"})
        assert allowed is False
        assert reason is not None
        assert "阻断模式" in reason

        # 安全的参数
        allowed, reason = policy.validate_args({"command": "ls -la"})
        assert allowed is True
        assert reason is None

    def test_validate_args_allowed(self):
        """测试参数白名单。"""
        policy = ToolSecurityPolicy(
            tool_name="read_file",
            permission=ToolPermission.READ,
            risk_level=RiskLevel.LOW,
            allowed_args=["/safe/path/.*", "/tmp/.*"],
        )

        # 允许的路径
        allowed, reason = policy.validate_args({"path": "/safe/path/file.txt"})
        assert allowed is True

        # 不允许的路径
        allowed, reason = policy.validate_args({"path": "/etc/passwd"})
        assert allowed is False

    def test_policy_to_dict(self):
        """测试策略序列化为字典。"""
        policy = ToolSecurityPolicy(
            tool_name="test_tool",
            permission=ToolPermission.WRITE,
            risk_level=RiskLevel.MEDIUM,
            requires_approval=False,
            max_calls_per_minute=10,
        )

        data = policy.to_dict()
        assert data["tool_name"] == "test_tool"
        assert data["permission"] == "write"
        assert data["risk_level"] == "medium"
        assert data["max_calls_per_minute"] == 10

    def test_policy_from_dict(self):
        """测试从字典创建策略。"""
        data = {
            "tool_name": "test_tool",
            "permission": "execute",
            "risk_level": "high",
            "requires_approval": True,
            "blocked_args": ["bad_pattern"],
            "max_calls_per_minute": 5,
        }

        policy = ToolSecurityPolicy.from_dict(data)
        assert policy.tool_name == "test_tool"
        assert policy.permission == ToolPermission.EXECUTE
        assert policy.risk_level == RiskLevel.HIGH
        assert policy.requires_approval is True


class TestDefaultPolicy:
    """测试默认策略创建。"""

    def test_create_default_read_policy(self):
        """测试创建读取类工具默认策略。"""
        policy = create_default_policy("read_file")

        assert policy.permission == ToolPermission.READ
        assert policy.risk_level == RiskLevel.LOW
        assert policy.requires_approval is False

    def test_create_default_execute_policy(self):
        """测试创建执行类工具默认策略。"""
        policy = create_default_policy("bash")

        assert policy.permission == ToolPermission.EXECUTE
        assert policy.risk_level == RiskLevel.HIGH
        assert policy.requires_approval is True
        assert len(policy.blocked_args) > 0  # 应该有阻断规则

    def test_create_default_admin_policy(self):
        """测试创建管理类工具默认策略。"""
        policy = create_default_policy("install_package")

        assert policy.permission == ToolPermission.ADMIN
        assert policy.risk_level == RiskLevel.CRITICAL
        assert policy.requires_approval is True


# ==================== Rate Limiter Tests ====================


class TestRateLimiter:
    """测试速率限制器。"""

    def test_allow_within_limit(self):
        """测试在限制范围内允许调用。"""
        limiter = RateLimiter(max_calls=5, time_window=60)

        # 前5次调用应该允许
        for _ in range(5):
            assert limiter.allow_call() is True

    def test_block_over_limit(self):
        """测试超出限制阻断调用。"""
        limiter = RateLimiter(max_calls=3, time_window=60)

        # 前3次允许
        for _ in range(3):
            limiter.allow_call()

        # 第4次应该被阻断
        assert limiter.allow_call() is False

    def test_reset_after_time_window(self):
        """测试时间窗口重置。"""
        limiter = RateLimiter(max_calls=2, time_window=1)  # 1秒窗口

        # 用完配额
        limiter.allow_call()
        limiter.allow_call()
        assert limiter.allow_call() is False

        # 等待窗口过去
        time.sleep(1.1)
        assert limiter.allow_call() is True


# ==================== Audit Logger Tests ====================


class TestAuditLogger:
    """测试审计日志器。"""

    def test_log_call(self, tmp_path):
        """测试记录调用日志。"""
        logger = AuditLogger(log_dir=tmp_path / "audit")

        entry = logger.log_call(
            tool_name="test_tool",
            args={"param": "value"},
            result="success",
            user_id="test_user",
        )

        assert entry.tool_name == "test_tool"
        assert entry.result == "success"
        assert entry.user_id == "test_user"

        # 检查日志文件存在
        log_files = list((tmp_path / "audit").glob("*.log"))
        assert len(log_files) > 0

    def test_sanitize_sensitive_args(self):
        """测试敏感参数脱敏。"""
        entry = AuditLogEntry(
            tool_name="test",
            args={
                "username": "john",
                "password": "secret123",
                "api_key": "key_abc123",
            },
            result="success",
        )

        # 敏感字段应该被脱敏
        assert entry.args["username"] == "john"
        assert entry.args["password"] == "***REDACTED***"
        assert entry.args["api_key"] == "***REDACTED***"

    def test_truncate_long_args(self):
        """测试长参数截断。"""
        long_value = "x" * 1000
        entry = AuditLogEntry(
            tool_name="test",
            args={"data": long_value},
            result="success",
        )

        # 应该被截断
        assert len(str(entry.args["data"])) <= 514  # 500 + "...[truncated]"

    def test_get_stats(self, tmp_path):
        """测试获取统计信息。"""
        logger = AuditLogger(log_dir=tmp_path / "audit")

        # 记录多次调用
        logger.log_call("tool1", {}, "success")
        logger.log_call("tool1", {}, "success")
        logger.log_call("tool2", {}, "blocked", blocked_reason="test")
        
        # 等待日志写入
        import time
        time.sleep(0.1)

        stats = logger.get_stats(force_recalculate=True)

        assert stats["total_calls"] == 3
        assert stats["success_calls"] == 2
        assert stats["blocked_calls"] == 1
        assert "tool1" in stats["calls_by_tool"]

    def test_log_rotation(self, tmp_path):
        """测试日志轮转。"""
        # 设置很小的轮转阈值
        logger = AuditLogger(
            log_dir=tmp_path / "audit",
            max_entries_per_file=2,
        )

        # 写入3条日志,应该触发轮转
        logger.log_call("tool1", {}, "success")
        logger.log_call("tool1", {}, "success")
        logger.log_call("tool1", {}, "success")

        # 应该有多个日志文件(或者计数器重置)
        assert logger.entry_count <= 2


# ==================== Security Governor Tests ====================


class TestSecurityGovernor:
    """测试安全治理器。"""

    def test_register_tool(self, tmp_path):
        """测试注册工具。"""
        governor = SecurityGovernor(audit_log_dir=str(tmp_path / "audit"))

        governor.register_tool("test_tool")
        assert "test_tool" in governor.policies

    def test_validate_call_allowed(self, tmp_path):
        """测试允许的调用。"""
        governor = SecurityGovernor(audit_log_dir=str(tmp_path / "audit"))

        # 注册一个低风险工具
        governor.register_tool(
            "safe_tool",
            ToolSecurityPolicy(
                tool_name="safe_tool",
                permission=ToolPermission.READ,
                risk_level=RiskLevel.LOW,
            ),
        )

        allowed, reason = governor.validate_call("safe_tool", {"param": "value"})
        assert allowed is True
        assert reason is None

    def test_validate_call_blocked(self, tmp_path):
        """测试阻断的调用。"""
        governor = SecurityGovernor(audit_log_dir=str(tmp_path / "audit"))

        # 注册一个有阻断规则的工具
        governor.register_tool(
            "dangerous_tool",
            ToolSecurityPolicy(
                tool_name="dangerous_tool",
                permission=ToolPermission.EXECUTE,
                risk_level=RiskLevel.HIGH,
                blocked_args=["rm -rf"],
            ),
        )

        allowed, reason = governor.validate_call(
            "dangerous_tool", {"command": "rm -rf /"}
        )
        assert allowed is False
        assert reason is not None

    def test_validate_call_rate_limited(self, tmp_path):
        """测试速率限制阻断。"""
        governor = SecurityGovernor(audit_log_dir=str(tmp_path / "audit"))

        # 注册一个限速工具
        governor.register_tool(
            "rate_limited_tool",
            ToolSecurityPolicy(
                tool_name="rate_limited_tool",
                permission=ToolPermission.READ,
                risk_level=RiskLevel.LOW,
                max_calls_per_minute=2,
            ),
        )

        # 前2次允许
        governor.validate_call("rate_limited_tool", {})
        governor.validate_call("rate_limited_tool", {})

        # 第3次应该被限速
        allowed, reason = governor.validate_call("rate_limited_tool", {})
        assert allowed is False
        assert "速率限制" in reason

    def test_validate_call_requires_approval(self, tmp_path):
        """测试需要审批的调用。"""
        governor = SecurityGovernor(audit_log_dir=str(tmp_path / "audit"))

        # 注册一个需要审批的工具
        governor.register_tool(
            "admin_tool",
            ToolSecurityPolicy(
                tool_name="admin_tool",
                permission=ToolPermission.ADMIN,
                risk_level=RiskLevel.CRITICAL,
                requires_approval=True,
            ),
        )

        allowed, reason = governor.validate_call("admin_tool", {})
        assert allowed is False
        assert "审批" in reason

    async def test_log_execution(self, tmp_path):
        """测试记录执行结果。"""
        governor = SecurityGovernor(audit_log_dir=str(tmp_path / "audit"))

        governor.log_execution(
            tool_name="test_tool",
            args={"param": "value"},
            success=True,
            user_id="test_user",
        )
        
        # 等待日志写入
        import time
        time.sleep(0.1)

        stats = governor.get_security_stats()
        assert stats["total_calls"] >= 1
        assert stats["success_calls"] >= 1

    async def test_violation_tracking(self, tmp_path):
        """测试违规追踪。"""
        governor = SecurityGovernor(audit_log_dir=str(tmp_path / "audit"))

        # 故意触发违规
        governor.register_tool(
            "blocked_tool",
            ToolSecurityPolicy(
                tool_name="blocked_tool",
                permission=ToolPermission.EXECUTE,
                risk_level=RiskLevel.HIGH,
                blocked_args=["dangerous"],
            ),
        )

        governor.validate_call("blocked_tool", {"command": "dangerous"})
        
        # 等待日志写入
        import time
        time.sleep(0.1)

        assert governor.violation_count >= 1
        violations = governor.get_recent_violations()
        assert len(violations) >= 1

    def test_export_import_policies(self, tmp_path):
        """测试策略导出导入。"""
        governor = SecurityGovernor(audit_log_dir=str(tmp_path / "audit"))

        # 注册工具
        governor.register_tool(
            "test_tool",
            ToolSecurityPolicy(
                tool_name="test_tool",
                permission=ToolPermission.WRITE,
                risk_level=RiskLevel.MEDIUM,
            ),
        )

        # 导出
        policies = governor.export_policies()
        assert len(policies) >= 1

        # 导入到新治理器
        governor2 = SecurityGovernor(audit_log_dir=str(tmp_path / "audit2"))
        governor2.import_policies(policies)

        assert "test_tool" in governor2.policies


# ==================== Integration Tests ====================


class TestMCPManagerIntegration:
    """测试MCP管理器集成。"""

    def test_manager_with_security_enabled(self):
        """测试启用安全治理的管理器。"""
        from mini_opencode.tools.mcp import MCPToolManager

        manager = MCPToolManager(security_enabled=True)

        assert manager.security_enabled is True
        assert manager.governor is not None

    def test_manager_with_security_disabled(self):
        """测试禁用安全治理的管理器。"""
        from mini_opencode.tools.mcp import MCPToolManager

        manager = MCPToolManager(security_enabled=False)

        assert manager.security_enabled is False
        assert manager.governor is None

    async def test_safe_execute_tool_disabled_security(self):
        """测试安全治理禁用时的执行。"""
        from mini_opencode.tools.mcp import MCPToolManager

        manager = MCPToolManager(security_enabled=False)

        allowed, result, reason = await manager.safe_execute_tool(
            tool_name="any_tool",
            args={"param": "value"},
        )

        # 禁用安全时应该总是允许
        assert allowed is True
        assert reason is None
