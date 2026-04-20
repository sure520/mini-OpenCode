"""MCP工具调用审计日志系统。

This module provides:
1. Audit log recording for all MCP tool calls
2. Call statistics and metrics
3. Security violation tracking
4. Log persistence and rotation
"""

from __future__ import annotations

import json
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import structlog

logger = structlog.get_logger()


class AuditLogEntry:
    """单次工具调用的审计日志条目。

    Attributes:
        timestamp: 调用时间戳
        tool_name: 工具名称
        args: 调用参数(脱敏后)
        result: 调用结果(success/failure/blocked)
        duration_ms: 调用耗时(毫秒)
        user_id: 用户ID
        session_id: 会话ID
        risk_level: 风险等级
        blocked_reason: 阻断原因(如果被阻断)
    """

    def __init__(
        self,
        tool_name: str,
        args: dict[str, Any],
        result: str,
        user_id: str = "default",
        session_id: str = "",
        risk_level: str = "low",
        blocked_reason: str | None = None,
    ) -> None:
        """初始化审计日志条目。

        Args:
            tool_name: 工具名称
            args: 调用参数
            result: 调用结果
            user_id: 用户ID
            session_id: 会话ID
            risk_level: 风险等级
            blocked_reason: 阻断原因
        """
        self.timestamp = datetime.now().isoformat()
        self.tool_name = tool_name
        self.args = self._sanitize_args(args)
        self.result = result
        self.user_id = user_id
        self.session_id = session_id
        self.risk_level = risk_level
        self.blocked_reason = blocked_reason
        self.duration_ms = 0

    def _sanitize_args(self, args: dict[str, Any]) -> dict[str, Any]:
        """脱敏处理参数(移除敏感信息)。

        Args:
            args: 原始参数

        Returns:
            脱敏后的参数
        """
        sanitized = {}
        sensitive_keys = {"password", "token", "api_key", "secret", "key"}

        for key, value in args.items():
            if any(sensitive in key.lower() for sensitive in sensitive_keys):
                sanitized[key] = "***REDACTED***"
            else:
                # 截断过长参数
                str_value = str(value)
                if len(str_value) > 500:
                    sanitized[key] = str_value[:500] + "...[truncated]"
                else:
                    sanitized[key] = value

        return sanitized

    def set_duration(self, start_time: float) -> None:
        """设置调用耗时。

        Args:
            start_time: 调用开始时间戳
        """
        self.duration_ms = int((time.time() - start_time) * 1000)

    def to_dict(self) -> dict[str, Any]:
        """转换为字典格式。"""
        return {
            "timestamp": self.timestamp,
            "tool_name": self.tool_name,
            "args": self.args,
            "result": self.result,
            "duration_ms": self.duration_ms,
            "user_id": self.user_id,
            "session_id": self.session_id,
            "risk_level": self.risk_level,
            "blocked_reason": self.blocked_reason,
        }

    def to_json(self) -> str:
        """转换为JSON字符串(单行格式,便于按行读取)。"""
        return json.dumps(self.to_dict(), ensure_ascii=False)


class AuditLogger:
    """MCP工具调用审计日志器。

    负责记录所有工具调用,提供统计分析和违规追踪。

    Attributes:
        log_dir: 日志存储目录
        max_entries_per_file: 单个日志文件最大条目数
        current_log_file: 当前日志文件路径
        entry_count: 当前日志文件条目计数
    """

    def __init__(
        self,
        log_dir: str | Path = ".logs/mcp_audit",
        max_entries_per_file: int = 10000,
    ) -> None:
        """初始化审计日志器。

        Args:
            log_dir: 日志存储目录
            max_entries_per_file: 单个日志文件最大条目数
        """
        self.log_dir = Path(log_dir)
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self.max_entries_per_file = max_entries_per_file
        self.current_log_file = self._get_log_file()
        self.entry_count = self._count_existing_entries()

        # 内存中的统计缓存
        self._stats_cache: dict[str, Any] = {}
        self._last_stats_update = 0.0

        logger.info(
            "mcp_audit.initialized",
            log_dir=str(self.log_dir),
            max_entries=max_entries_per_file,
        )

    def _get_log_file(self) -> Path:
        """获取当前日志文件路径(按日期分文件)。"""
        date_str = datetime.now().strftime("%Y-%m-%d")
        return self.log_dir / f"mcp_audit_{date_str}.log"

    def _count_existing_entries(self) -> int:
        """计算当前日志文件已有条目数。"""
        if not self.current_log_file.exists():
            return 0

        count = 0
        try:
            with open(self.current_log_file, "r", encoding="utf-8") as f:
                for line in f:
                    if line.strip():
                        count += 1
        except Exception:
            pass

        return count

    def log_call(
        self,
        tool_name: str,
        args: dict[str, Any],
        result: str,
        user_id: str = "default",
        session_id: str = "",
        risk_level: str = "low",
        blocked_reason: str | None = None,
    ) -> AuditLogEntry:
        """记录一次工具调用。

        Args:
            tool_name: 工具名称
            args: 调用参数
            result: 调用结果
            user_id: 用户ID
            session_id: 会话ID
            risk_level: 风险等级
            blocked_reason: 阻断原因

        Returns:
            创建的审计日志条目
        """
        entry = AuditLogEntry(
            tool_name=tool_name,
            args=args,
            result=result,
            user_id=user_id,
            session_id=session_id,
            risk_level=risk_level,
            blocked_reason=blocked_reason,
        )

        # 检查是否需要轮转日志文件
        if self.entry_count >= self.max_entries_per_file:
            self._rotate_log_file()

        # 写入日志
        try:
            with open(self.current_log_file, "a", encoding="utf-8") as f:
                f.write(entry.to_json() + "\n")
            self.entry_count += 1

            # 记录到structlog
            log_level = "warning" if result == "blocked" else "debug"
            getattr(logger, log_level)(
                "mcp_audit.call_logged",
                tool=tool_name,
                result=result,
                risk_level=risk_level,
                duration_ms=entry.duration_ms,
            )

        except Exception as e:
            logger.error("mcp_audit.log_write_failed", error=str(e))

        return entry

    def _rotate_log_file(self) -> None:
        """轮转日志文件。"""
        self.current_log_file = self._get_log_file()
        self.entry_count = 0
        logger.info("mcp_audit.log_rotated", new_file=str(self.current_log_file))

    def get_stats(
        self,
        hours: int = 24,
        force_recalculate: bool = False,
    ) -> dict[str, Any]:
        """获取调用统计信息。

        Args:
            hours: 统计最近N小时的数据
            force_recalculate: 是否强制重新计算

        Returns:
            统计信息字典
        """
        now = time.time()

        # 使用缓存(5分钟内有效)
        if not force_recalculate and self._stats_cache and (now - self._last_stats_update) < 300:
            return self._stats_cache

        # 读取日志文件计算统计
        stats = {
            "total_calls": 0,
            "success_calls": 0,
            "failed_calls": 0,
            "blocked_calls": 0,
            "avg_duration_ms": 0.0,
            "calls_by_tool": {},
            "calls_by_risk": {},
            "security_violations": [],
            "time_range_hours": hours,
        }

        total_duration = 0
        
        # 计算截止时间(简化处理:如果hours=0则不过滤)
        cutoff_time = "" if hours == 0 else ""

        try:
            log_file = self._get_log_file()
            if log_file.exists():
                with open(log_file, "r", encoding="utf-8") as f:
                    for line in f:
                        if not line.strip():
                            continue

                        try:
                            entry = json.loads(line)

                            # 时间过滤(简化版:当前不实现复杂时间计算)
                            # TODO: 实现精确的时间过滤逻辑
                            if cutoff_time:
                                continue

                            stats["total_calls"] += 1

                            result = entry.get("result", "")
                            if result == "success":
                                stats["success_calls"] += 1
                            elif result == "blocked":
                                stats["blocked_calls"] += 1
                                stats["security_violations"].append({
                                    "tool": entry.get("tool_name"),
                                    "reason": entry.get("blocked_reason"),
                                    "timestamp": entry.get("timestamp"),
                                })
                            else:
                                stats["failed_calls"] += 1

                            duration = entry.get("duration_ms", 0)
                            total_duration += duration

                            # 按工具统计
                            tool_name = entry.get("tool_name", "unknown")
                            stats["calls_by_tool"][tool_name] = (
                                stats["calls_by_tool"].get(tool_name, 0) + 1
                            )

                            # 按风险等级统计
                            risk = entry.get("risk_level", "low")
                            stats["calls_by_risk"][risk] = (
                                stats["calls_by_risk"].get(risk, 0) + 1
                            )

                        except json.JSONDecodeError:
                            continue

        except Exception as e:
            logger.error("mcp_audit.stats_calculation_failed", error=str(e))

        # 计算平均耗时
        if stats["total_calls"] > 0:
            stats["avg_duration_ms"] = total_duration / stats["total_calls"]

        # 更新缓存
        self._stats_cache = stats
        self._last_stats_update = now

        return stats

    def get_recent_violations(self, limit: int = 10) -> list[dict[str, Any]]:
        """获取最近的安全违规记录。

        Args:
            limit: 返回记录数量限制

        Returns:
            违规记录列表
        """
        stats = self.get_stats(force_recalculate=True)
        violations = stats.get("security_violations", [])
        return violations[-limit:]

    def clear_logs(self, days_old: int = 7) -> int:
        """清理旧日志文件。

        Args:
            days_old: 清理N天前的日志

        Returns:
            清理的文件数量
        """
        import os

        cleaned = 0
        cutoff_date = datetime.now()
        cutoff_date = cutoff_date.replace(
            day=cutoff_date.day - days_old
        ).strftime("%Y-%m-%d")

        try:
            for log_file in self.log_dir.glob("mcp_audit_*.log"):
                # 从文件名提取日期
                date_str = log_file.stem.replace("mcp_audit_", "")
                if date_str < cutoff_date:
                    os.remove(log_file)
                    cleaned += 1
                    logger.info("mcp_audit.old_log_cleaned", file=str(log_file))
        except Exception as e:
            logger.error("mcp_audit.log_cleanup_failed", error=str(e))

        return cleaned
