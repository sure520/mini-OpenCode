"""结构化日志配置

这个模块配置了结构化日志系统，并抑制第三方库的HTTP请求日志输出。
这对于TUI应用至关重要，因为HTTP日志会干扰终端界面渲染。
"""
import logging
import os
import sys

import structlog

# 抑制第三方库的HTTP请求日志（会干扰TUI界面）
# 这些库默认会将HTTP请求详情输出到stdout，破坏Textual界面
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
    # LangGraph开发服务器文件监听（检查点文件刷新触发）
    "watchfiles",
    "watchfiles.main",
]


def _suppress_third_party_logging() -> None:
    """抑制第三方库的HTTP请求日志。
    
    这些日志会直接输出到stdout，破坏TUI界面的渲染。
    将日志级别设置为WARNING，只显示警告和错误。
    """
    for logger_name in SUPPRESSED_LOGGERS:
        logger = logging.getLogger(logger_name)
        logger.setLevel(logging.WARNING)
        # 不传播到父logger
        logger.propagate = False


# 在模块加载时执行抑制
_suppress_third_party_logging()


# 配置 structlog
structlog.configure(
    processors=[
        # 添加时间戳
        structlog.stdlib.add_log_level,
        structlog.stdlib.PositionalArgumentsFormatter(),
        # 添加进程和线程信息
        structlog.processors.StackInfoRenderer(),
        # format_exc_info removed: use explicit logger.warning/error with error= instead
        # of exc_info=True to avoid verbose stack traces in console output
        # 格式化输出
        structlog.dev.ConsoleRenderer(
            colors=True,  # 启用彩色输出
        ),
    ],
    # 使用标准库的 logger
    logger_factory=structlog.stdlib.LoggerFactory(),
    # 使用标准库的处理器
    wrapper_class=structlog.stdlib.BoundLogger,
    # 缓存标准库的 logger
    cache_logger_on_first_use=True,
)


def get_logger(name: str):
    """获取结构化日志记录器
    
    Args:
        name: 日志记录器名称
        
    Returns:
        结构化日志记录器
    """
    return structlog.get_logger(name)


# 配置标准库日志
# TUI 应用必须将根日志级别设为 WARNING，避免业务日志破坏界面
root_logger = logging.getLogger()
root_logger.setLevel(logging.WARNING)  # 只显示 WARNING 和 ERROR

# 移除默认处理器
for handler in root_logger.handlers[:]:
    root_logger.removeHandler(handler)

# 添加文件处理器（保存所有日志到文件，不干扰 TUI）
try:
    from pathlib import Path
    log_dir = Path.home() / ".mini-opencode" / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / "app.log"
    
    file_handler = logging.FileHandler(log_file, encoding="utf-8")
    file_handler.setLevel(logging.DEBUG)  # 文件记录所有级别
    
    file_formatter = structlog.stdlib.ProcessorFormatter(
        processor=structlog.dev.ConsoleRenderer(colors=False),
    )
    file_handler.setFormatter(file_formatter)
    root_logger.addHandler(file_handler)
except Exception:
    # 如果文件日志失败，静默忽略
    pass

# 添加控制台处理器（仅输出 WARNING 和 ERROR）
console_handler = logging.StreamHandler()
console_handler.setLevel(logging.WARNING)  # TUI 应用只显示警告和错误

# 使用 structlog 的 ProcessorFormatter
formatter = structlog.stdlib.ProcessorFormatter(
    processor=structlog.dev.ConsoleRenderer(),
)
console_handler.setFormatter(formatter)
root_logger.addHandler(console_handler)
