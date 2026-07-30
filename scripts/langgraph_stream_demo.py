"""LangGraph 流式输出实验脚本（手动运行，非测试用例）。

用法：
    .venv\\Scripts\\activate.ps1
    $env:DASHSCOPE_API_KEY='<your-key>'
    python scripts/langgraph_stream_demo.py

原位置为 tests/test_langgraph_types.py，因其在 pytest 收集阶段就发起真实
API 调用且硬编码密钥，已按辅助脚本规范迁移至 scripts/ 并改为环境变量供
密钥。langgraph 1.2 的 stream(stream_mode="messages") 产出结构可能为
(message, metadata) 或含命名空间的三元组，此处做了兼容处理。
"""

import os
import sys

from langchain.agents import create_agent
from langchain.tools import tool
from langchain_core.messages import AIMessageChunk
from langchain_openai import ChatOpenAI


@tool()
def get_weather(city: str) -> str:
    """Get weather for a given city."""
    return f"It's always sunny in {city}!"


def main() -> None:
    api_key = os.environ.get("DASHSCOPE_API_KEY")
    if not api_key:
        sys.exit("请先设置 DASHSCOPE_API_KEY 环境变量")

    model = ChatOpenAI(
        model_name="qwen-plus",
        api_key=api_key,
        base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
    )
    agent = create_agent(model=model, tools=[get_weather])

    merged = None
    for chunk in agent.stream(
        {"messages": [{"role": "user", "content": "大连的天气怎么样?"}]},
        stream_mode="messages",
    ):
        # 兼容 (message, metadata) 与 (namespace, message, metadata) 两种结构
        message = chunk[-2] if len(chunk) >= 2 else chunk[0]
        if merged is None:
            merged = message
        elif isinstance(message, AIMessageChunk):
            merged += message
        print(message)

    print("-----------------")
    print(merged)


if __name__ == "__main__":
    main()
