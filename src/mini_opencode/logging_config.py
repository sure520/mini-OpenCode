"""结构化日志配置

这个模块配置了结构化日志系统，采用白名单模式隔离项目与第三方日志。

日志架构（白名单模式）：
- 根日志器（root）：WARNING 级别 → 控制台，不接管文件日志
  → 第三方库 DEBUG/INFO 自动被拦截，无需手动维护黑名单
- 项目日志器（mini_opencode）：DEBUG 级别 → app_{date}.log（JSON）
  → 仅项目代码的 DEBUG+ 消息进入文件，不受第三方干扰
- Agent 日志器（mini_opencode.agent）：DEBUG 级别 → agent_{date}.log（JSON）
  → AI 代理行为独立记录，不传播到 app 日志
- Subagent 日志器（mini_opencode.agent.subagent）：DEBUG 级别 → agent_{date}.log（JSON）
  → 子智能体内部行为（LLM 调用、工具执行）复用 agent 日志文件
- 控制台：WARNING+，保护 TUI 界面不受日志干扰
- 项目级隔离：每个项目独立目录 ~/.mini-opencode/projects/{slug}/logs/
- 未配置项目时回退到 ~/.mini-opencode/logs/
"""

import hashlib
import json
import logging
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

import structlog
from langchain_core.messages import BaseMessage, message_to_dict

# 已知在 INFO+ 级别也产生噪音的第三方库（设置为 WARNING 并禁止传播）
# 注意：纯 DEBUG 噪音已被 root WARNING 自动拦截，无需在此列出
SUPPRESSED_LOGGERS = [
    # HTTP客户端 — INFO 级别也会输出请求详情
    "httpx",
    "httpcore",
    "urllib3",
    "requests",
    # 向量数据库 / AI API 客户端
    "qdrant_client",
    "openai",
    "openai._base_client",
    # 异步事件循环 / WebSocket 连接噪音
    "asyncio",
    "websockets",
]

# 全局日志根目录（未配置项目时的默认路径）
LOG_BASE = Path.home() / ".mini-opencode"
LOG_DIR = LOG_BASE / "logs"

# 当前项目的日志目录（模块加载时用默认路径，项目确定后切换）
_current_log_dir: Path = LOG_DIR
_current_project_slug: str | None = None

# 项目根日志器名称（用于白名单模式）
PROJECT_LOGGER_NAME = "mini_opencode"
# Agent 日志器名称（用于 get_agent_logger）
AGENT_LOGGER_NAME = "mini_opencode.agent"
# Subagent 日志器名称（用于 get_subagent_logger）
SUBAGENT_LOGGER_NAME = "mini_opencode.agent.subagent"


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
            processor=structlog.processors.JSONRenderer(ensure_ascii=False),
        )
    else:
        formatter = structlog.stdlib.ProcessorFormatter(
            processor=structlog.dev.ConsoleRenderer(colors=False),
        )
    handler.setFormatter(formatter)
    return handler


# ---------------------------------------------------------------------------
# 配置根日志器（WARNING 级别，仅控制台输出，不接管文件日志）
# ---------------------------------------------------------------------------

root_logger = logging.getLogger()
root_logger.setLevel(logging.WARNING)

# 移除默认处理器
for handler in root_logger.handlers[:]:
    root_logger.removeHandler(handler)

# 控制台处理器（WARNING+，保护 TUI 不被 DEBUG/INFO 干扰）
console_handler = logging.StreamHandler()
console_handler.setLevel(logging.WARNING)
console_formatter = structlog.stdlib.ProcessorFormatter(
    processor=structlog.dev.ConsoleRenderer(colors=True),
)
console_handler.setFormatter(console_formatter)
root_logger.addHandler(console_handler)


# ---------------------------------------------------------------------------
# 项目日志器（白名单核心：仅 mini_opencode.* 的 DEBUG+ 写入 app 文件）
# ---------------------------------------------------------------------------

project_logger = logging.getLogger(PROJECT_LOGGER_NAME)
project_logger.setLevel(logging.DEBUG)
project_logger.propagate = True  # WARNING+ 传播到 root → 控制台可见

# 项目文件日志（JSON 格式，按日期命名）
try:
    project_logger.addHandler(_create_file_handler("app", json_format=True))
except Exception:
    pass


# ---------------------------------------------------------------------------
# Agent 专属日志器
# ---------------------------------------------------------------------------

agent_logger = logging.getLogger(AGENT_LOGGER_NAME)
agent_logger.setLevel(logging.DEBUG)
agent_logger.propagate = False  # 不传播，避免进入 app 日志造成重复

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


def get_subagent_logger(subagent_name: str):
    """获取子智能体专属日志记录器。

    复用 Agent 日志器的 agent_{date}.log 文件，额外绑定 ``subagent``
    字段以便按子智能体筛选。专用于记录子智能体内部行为：
    LLM 调用、工具执行、消息流、错误。

    Args:
        subagent_name: 子智能体名称（planner/coder/tester/debugger/explore）。

    Returns:
        绑定了 agent + subagent 上下文的结构化日志记录器
    """
    return structlog.get_logger(SUBAGENT_LOGGER_NAME).bind(
        component="subagent",
        subagent=subagent_name,
        session_id=_current_session_id(),
    )


def _current_session_id() -> str:
    """生成当前进程的会话 ID（首次调用时生成，后续复用）。

    使用模块级缓存确保同一进程的所有日志条目共享相同的
    session_id，包括主 agent、子智能体、app 日志。
    """
    global _cached_session_id
    if _cached_session_id is None:
        _cached_session_id = datetime.now().strftime("%Y%m%d_%H%M%S")
    return _cached_session_id


# 模块级会话 ID 缓存（惰性初始化）
_cached_session_id: str | None = None

# 子智能体追踪序号（按子智能体名分别计数）
_subagent_trace_seq: dict[str, int] = {}


def _trace_dir() -> Path | None:
    """返回子智能体追踪文件的存储目录（在 history 目录之下）。

    路径: ~/.mini-opencode/projects/{slug}/history/{session_id}_subagent
    未配置项目时返回 None。
    """
    session_id = _current_session_id()
    if _current_project_slug is None:
        return None
    td = _current_log_dir.parent / "history" / f"{session_id}_subagent"
    td.mkdir(parents=True, exist_ok=True)
    return td


def save_subagent_trace(
    subagent_name: str,
    messages: list[BaseMessage],
) -> str | None:
    """保存子智能体的完整 ReAct 执行轨迹到 JSON 文件。

    文件名格式: {session_id}_subagent_{name}_{seq:03d}.json
    存储目录: ~/.mini-opencode/projects/{slug}/history/

    Args:
        subagent_name: 子智能体名称 (planner/coder/tester/debugger/explore)
        messages: 子智能体 ainvoke() 返回的完整 messages 列表

    Returns:
        写入的文件绝对路径，未配置项目时返回 None
    """
    td = _trace_dir()
    if td is None:
        return None

    session_id = _current_session_id()
    seq = _subagent_trace_seq.get(subagent_name, 0) + 1
    _subagent_trace_seq[subagent_name] = seq

    filename = f"{session_id}_subagent_{subagent_name}_{seq:03d}.json"
    filepath = td / filename

    data: dict[str, Any] = {
        "session_id": session_id,
        "subagent": subagent_name,
        "call_index": seq,
        "timestamp": datetime.now().isoformat(),
        "message_count": len(messages),
        "messages": [message_to_dict(m) for m in messages],
    }

    with open(filepath, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    return str(filepath)


def configure_project_log_dir(project_root: str | Path) -> None:
    """配置项目专属日志目录，替换项目日志器和 Agent 日志器的文件处理器。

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

    # --- 替换 project_logger 的文件处理器 ---
    _replace_file_handlers(project_logger, "app")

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
