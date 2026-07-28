from langchain.agents import create_agent
from langchain_openai import ChatOpenAI
from langchain_core.messages import HumanMessage, AIMessageChunk, SystemMessage, ToolMessage


from langchain.tools import tool

@tool()
def get_weather(city: str) -> str:
    """Get weather for a given city."""

    return f"It's always sunny in {city}!"

model = ChatOpenAI(
    model_name="qwen-plus",
    api_key="sk-c7624bc850eb446ebab68fc13aded1a2",
    base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
    )

agent = create_agent(
    model=model,
    tools=[get_weather],
)
messages = None  # 拼接所有消息
for message, metadata in agent.stream(
    {"messages": [{"role": "user", "content": "大连的天气怎么样?"}]},
    stream_mode="messages",
    version="v2",
):
    # if isinstance(message, AIMessageChunk):
    #     if message.tool_calls:
    #         print()
    #         print("-----------------")
    #         print(f"工具调用参数: {message.tool_calls}")
    #     else:
    #         print(message.content, end="")
    # elif isinstance(message, ToolMessage):
    #     print()
    #     print("-----------------")
    #     print(f"工具调用结果: {message.content}")
    if messages is None:
        messages = message
    if isinstance(message, AIMessageChunk):
        messages += message
    print(message)

print("-----------------")
print(messages)
   