"""单会话复杂任务执行器 — 由 bench_complex_tasks.py 以独立子进程调用。

每个子进程拥有独立的 PROJECT_ROOT（环境变量注入）、checkpoint 文件与
thread_id，满足并发会话隔离要求。HITL 工具确认自动以 "yes" 放行。
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from typing import Any

MAX_RESUME_ROUNDS = 60


async def run_session(task: dict[str, Any]) -> None:
    os.environ.setdefault("LANGCHAIN_TRACING_V2", "false")
    os.environ["LANGSMITH_TRACING"] = "false"

    from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
    from langgraph.types import Command

    from mini_opencode.agents.coding_agent import create_coding_agent

    async with AsyncSqliteSaver.from_conn_string(task["checkpoint_path"]) as saver:
        agent = create_coding_agent(checkpointer=saver)
        config: dict[str, Any] = {
            "configurable": {"thread_id": task["thread_id"]},
            "recursion_limit": task.get("recursion_limit", 150),
        }
        result = await agent.ainvoke(
            {"messages": [{"role": "user", "content": task["prompt"]}]}, config=config
        )
        rounds = 0
        while rounds < MAX_RESUME_ROUNDS:
            interrupts = result.get("__interrupt__") if isinstance(result, dict) else None
            if not interrupts:
                break
            # 多个待处理中断（并行工具调用）必须按 interrupt id 逐个应答；
            # 单个中断用标量 resume 即可。
            if len(interrupts) == 1:
                resume_cmd = Command(resume="yes")
            else:
                resume_cmd = Command(resume={itp.id: "yes" for itp in interrupts})
            result = await agent.ainvoke(resume_cmd, config=config)
            rounds += 1
        final = result["messages"][-1]
        content = getattr(final, "content", "")
        print(f"BENCH_RUNNER_DONE resumes={rounds} last={str(content)[:120]!r}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--task-json", required=True)
    args = parser.parse_args()
    with open(args.task_json, encoding="utf-8") as fh:
        task = json.load(fh)
    try:
        asyncio.run(asyncio.wait_for(run_session(task), timeout=task.get("timeout", 480)))
    except asyncio.TimeoutError:
        print("BENCH_RUNNER_TIMEOUT", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
