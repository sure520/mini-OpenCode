"""结构化日志配置

这个模块配置了结构化日志系统，并抑制第三方库的HTTP请求日志输出。
这对于TUI应用至关重要，因为HTTP日志会干扰终端界面渲染。

日志架构：
- 控制台：仅 WARNING 及以上，不干扰 TUI
- 项目级日志隔离：每个项目独立日志目录
  ~/.mini-opencode/projects/{project_slug}/logs/
    ├── app_{date}.log    — 通用文件日志，JSON 格式
    └── agent_{date}.log  — Agent 专属日志，记录 AI 代理详细行为
- 未配置项目时回退到 ~/.mini-opencode/logs/
- 按日期自动分割，便于追溯和调试
"""

import hashlib
import json
import logging
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import structlog

# 抑制第三方库的HTTP请求日志（会干扰TUI界面）
SUPPRESSED_LOGGERS = [
    # HTTP客户端库
    "httpx",
    "httpcore",
    "urllib3",
    "requests",
    # Qdrant向量数据库客户端
    "qdrant_client",
    # OpenAI客户端
    "openai",
    "openai._base_client",
    # 异步和连接相关
    "asyncio",
    "websockets",
    "http11",
    "hpack",
    # Mem0相关
    "mem0",
    "mem0ai",
    # LangGraph开发服务器文件监听
    "watchfiles",
    "watchfiles.main",
]

# 全局日志根目录（未配置项目时的默认路径）
LOG_BASE = Path.home() / ".mini-opencode"
LOG_DIR = LOG_BASE / "logs"

# 当前项目的日志目录（模块加载时用默认路径，项目确定后切换）
_current_log_dir: Path = LOG_DIR
_current_project_slug: str | None = None

# Agent 日志器名称（用于 get_agent_logger）
AGENT_LOGGER_NAME = "mini_opencode.agent"


def _project_slug(project_root: Path) -> str:
    """根据项目根路径生成唯一且可读的目录名。

    格式: {hash8}_{dirname}
    例如: a1b2c3d4_mini-OpenCode

    Args:
        project_root: 项目根目录的绝对路径

    Returns:
        适合用作目录名的项目标识字符串
    """
    resolved = str(project_root.resolve())
    hash_part = hashlib.md5(resolved.encode()).hexdigest()[:8]
    name_part = project_root.resolve().name
    return f"{hash_part}_{name_part}"


def _suppress_third_party_logging() -> None:
    """抑制第三方库的HTTP请求日志。"""
    for logger_name in SUPPRESSED_LOGGERS:
        logger = logging.getLogger(logger_name)
        logger.setLevel(logging.WARNING)
        logger.propagate = False


# 模块加载时执行抑制
_suppress_third_party_logging()


# ---------------------------------------------------------------------------
# JSON 处理器：将 structlog 事件渲染为 JSON 行
# ---------------------------------------------------------------------------

def _json_renderer(logger: object, name: str, event_dict: dict) -> str:
    """将 structlog 事件字典渲染为 JSON 字符串。

    确保每条日志都是合法的单行 JSON，包含 ISO 8601 时间戳。
    """
    # 添加时间戳
    event_dict["timestamp"] = datetime.now(timezone.utc).isoformat()
    # 确保 event 字段存在
    if "event" not in event_dict:
        event_dict["event"] = name
    try:
        return json.dumps(event_dict, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        # 降级：用 repr 处理不可序列化的值
        return json.dumps(
            {k: repr(v) for k, v in event_dict.items()},
            ensure_ascii=False,
        )


# ---------------------------------------------------------------------------
# structlog 全局配置
# ---------------------------------------------------------------------------

structlog.configure(
    processors=[
        structlog.stdlib.add_log_level,
        structlog.stdlib.PositionalArgumentsFormatter(),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
        structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
    ],
    context_class=dict,
    logger_factory=structlog.stdlib.LoggerFactory(),
    wrapper_class=structlog.stdlib.BoundLogger,
    cache_logger_on_first_use=True,
)


def _today_log_filename(prefix: str) -> Path:
    """生成按日期命名的日志文件路径（使用当前项目日志目录）。"""
    _current_log_dir.mkdir(parents=True, exist_ok=True)
    date_str = datetime.now().strftime("%Y-%m-%d")
    return _current_log_dir / f"{prefix}_{date_str}.log"


def _create_file_handler(
    prefix: str,
    level: int = logging.DEBUG,
    json_format: bool = True,
) -> logging.Handler:
    """创建按日期命名的文件处理器。

    Args:
        prefix: 文件名前缀（如 "app" 或 "agent"）
        level: 日志级别
        json_format: 是否使用 JSON 格式（True）或人类可读格式（False）
    """
    log_file = _today_log_filename(prefix)
    handler = logging.FileHandler(log_file, encoding="utf-8")
    handler.setLevel(level)

    if json_format:
        formatter = structlog.stdlib.ProcessorFormatter(
            processor=structlog.processors.JSONRenderer(),
        )
    else:
        formatter = structlog.stdlib.ProcessorFormatter(
            processor=structlog.dev.ConsoleRenderer(colors=False),
        )
    handler.setFormatter(formatter)
    return handler


# ---------------------------------------------------------------------------
# 配置根日志器
# ---------------------------------------------------------------------------

root_logger = logging.getLogger()
root_logger.setLevel(logging.DEBUG)  # 允许所有级别到处理器

# 移除默认处理器
for handler in root_logger.handlers[:]:
    root_logger.removeHandler(handler)

# 通用文件日志（JSON 格式，按日期命名）
try:
    root_logger.addHandler(_create_file_handler("app", json_format=True))
except Exception:
    pass

# 控制台处理器（仅 WARNING 及以上，保护 TUI）
console_handler = logging.StreamHandler()
console_handler.setLevel(logging.WARNING)
console_formatter = structlog.stdlib.ProcessorFormatter(
    processor=structlog.dev.ConsoleRenderer(colors=True),
)
console_handler.setFormatter(console_formatter)
root_logger.addHandler(console_handler)


# ---------------------------------------------------------------------------
# Agent 专属日志器
# ---------------------------------------------------------------------------

agent_logger = logging.getLogger(AGENT_LOGGER_NAME)
agent_logger.setLevel(logging.DEBUG)
agent_logger.propagate = False  # 不传播到根日志器，避免重复

# Agent 文件日志（JSON 格式，按日期命名）
try:
    agent_logger.addHandler(_create_file_handler("agent", json_format=True))
except Exception:
    pass


# ---------------------------------------------------------------------------
# 公共 API
# ---------------------------------------------------------------------------

def get_logger(name: str):
    """获取结构化日志记录器。

    Args:
        name: 日志记录器名称

    Returns:
        结构化日志记录器
    """
    return structlog.get_logger(name)


def get_agent_logger():
    """获取 Agent 专属日志记录器。

    返回的 logger 写入项目专属日志目录下的 agent_{date}.log，
    专用于记录 AI 代理行为（启动/停止、工具调用、消息处理、错误）。

    Returns:
        绑定了 agent 上下文的结构化日志记录器
    """
    return structlog.get_logger(AGENT_LOGGER_NAME).bind(
        component="agent",
        session_id=_current_session_id(),
    )


def _current_session_id() -> str:
    """生成当前会话 ID（进程启动时间）。"""
    return datetime.now().strftime("%Y%m%d_%H%M%S")


def configure_project_log_dir(project_root: str | Path) -> None:
    """配置项目专属日志目录，替换根日志器和 Agent 日志器的文件处理器。

    调用后，app 和 agent 日志将写入项目专属目录：
    ~/.mini-opencode/projects/{project_slug}/logs/

    未调用时回退到默认全局目录 ~/.mini-opencode/logs/。

    Args:
        project_root: 项目根目录路径
    """
    global _current_log_dir, _current_project_slug

    root_path = Path(project_root).resolve()
    slug = _project_slug(root_path)

    # 如果项目 slug 没变，无需重复配置
    if _current_project_slug == slug:
        return

    _current_project_slug = slug
    _current_log_dir = LOG_BASE / "projects" / slug / "logs"

    # --- 替换 root_logger 的文件处理器 ---
    _replace_file_handlers(root_logger, "app")

    # --- 替换 agent_logger 的文件处理器 ---
    _replace_file_handlers(agent_logger, "agent")


def _replace_file_handlers(target_logger: logging.Logger, prefix: str) -> None:
    """移除旧的文件处理器并添加新的项目专属文件处理器。

    Args:
        target_logger: 目标日志记录器
        prefix: 日志文件前缀（"app" 或 "agent"）
    """
    # 移除现有的 FileHandler（保留非文件 handler，如控制台）
    for handler in target_logger.handlers[:]:
        if isinstance(handler, logging.FileHandler):
            target_logger.removeHandler(handler)

    # 添加新的项目专属文件处理器
    try:
        target_logger.addHandler(_create_file_handler(prefix, json_format=True))
    except Exception:
        pass
