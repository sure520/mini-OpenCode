"""langgraph dev 启动包装器 — 在 uvicorn 初始化前注入文件过滤补丁。

用法: python -m mini_opencode._run_dev [--config langgraph_workflow.json]
等价于: langgraph dev --no-browser --allow-blocking [额外参数]
区别: 本包装器预先导入 _dev_patch 来修复 uvicorn 的 watch_filter=None 问题。
"""
import sys

import mini_opencode._dev_patch  # noqa: F401 — 副作用：修补 uvicorn watchfiles
from langgraph_cli.cli import cli

if __name__ == "__main__":
    cli(
        ["dev", "--no-browser", "--allow-blocking"] + sys.argv[1:],
        standalone_mode=False,
    )
