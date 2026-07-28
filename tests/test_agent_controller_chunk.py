"""测试打印 agent_controller.py 中异步循环的 chunk 数据结构。"""

import asyncio
import json
from typing import Any

from langchain_core.messages import AIMessageChunk, HumanMessage, ToolMessage

from mini_opencode.agents import create_coding_agent


def print_separator(title: str = "") -> None:
    """打印分隔线。"""
    print("\n" + "=" * 80)
    if title:
        print(f"  {title}")
        print("=" * 80)


def print_chunk_structure(event_type: str, chunk: Any, index: int) -> None:
    """打印 chunk 的详细结构。"""
    print_separator(f"Chunk #{index} - Event Type: {event_type}")
    
    print(f"\n📦 Chunk 类型：{type(chunk)}")
    
    # 根据 event_type 分别处理
    if event_type == "messages":
        print("\n📋 Messages 模式:")
        if isinstance(chunk, tuple) and len(chunk) == 2:
            message_chunk, metadata = chunk
            print(f"  - Message 类型：{type(message_chunk)}")
            print(f"  - Metadata: {metadata}")
            
            if isinstance(message_chunk, AIMessageChunk):
                print(f"\n  AIMessageChunk 内容:")
                print(f"    • content 类型：{type(message_chunk.content)}")
                print(f"    • content 值：{repr(message_chunk.content[:100] if len(message_chunk.content) > 100 else message_chunk.content)}")
                print(f"    • additional_kwargs: {message_chunk.additional_kwargs}")
                print(f"    • response_metadata: {message_chunk.response_metadata}")
                print(f"    • tool_calls: {message_chunk.tool_calls}")
                print(f"    • tool_call_chunks: {message_chunk.tool_call_chunks}")
        else:
            print(f"  - Chunk 不是 tuple，内容：{repr(chunk)}")
    
    elif event_type == "updates":
        print("\n📋 Updates 模式:")
        if isinstance(chunk, dict):
            print(f"  - Chunk 键：{list(chunk.keys())}")
            for role, role_data in chunk.items():
                print(f"\n  Role: {role}")
                print(f"    类型：{type(role_data)}")
                if isinstance(role_data, dict):
                    print(f"    键：{list(role_data.keys())}")
                    messages = role_data.get('messages', [])
                    if messages:
                        print(f"    📄 Messages 数量：{len(messages)}")
                        for i, msg in enumerate(messages):
                            print(f"\n      Message #{i}:")
                            print(f"        类型：{type(msg)}")
                            if hasattr(msg, 'content'):
                                content = msg.content
                                content_preview = content[:100] if len(content) > 100 else content
                                print(f"        content: {repr(content_preview)}")
                            if hasattr(msg, 'tool_calls'):
                                print(f"        tool_calls: {msg.tool_calls}")
                            if hasattr(msg, 'tool_call_id'):
                                print(f"        tool_call_id: {msg.tool_call_id}")
                else:
                    print(f"    内容：{repr(role_data)}")
        else:
            print(f"  - Chunk 不是 dict，内容：{repr(chunk)}")
    
    else:
        print(f"\n❓ 未知的 event_type: {event_type}")
        print(f"Chunk 内容：{repr(chunk)}")


async def test_chunk_structure() -> None:
    """测试并打印 chunk 结构。"""
    print_separator("开始测试 Agent Stream Chunk 结构")
    
    # 创建 agent
    print("\n⏳ 正在创建 agent...")
    agent = create_coding_agent()
    print("✅ Agent 创建完成")
    
    # 发送测试消息
    test_message = HumanMessage(content="你好，请简单介绍一下你自己")
    print(f"\n💬 发送测试消息：{test_message.content}")
    
    chunk_index = 0
    all_chunks = []
    
    print_separator("开始 Stream")
    
    try:
        async for event_type, chunk in agent.astream(
            {"messages": [test_message]},
            stream_mode=["messages", "updates"],
            config={"recursion_limit": 100, "thread_id": "thread_1"},
        ):
            # 收集所有 chunk
            all_chunks.append((event_type, chunk))
            
            # 打印前 20 个 chunk 的详细结构
            if chunk_index < 20:
                print_chunk_structure(event_type, chunk, chunk_index)
            
            chunk_index += 1
            
            # 限制测试的 chunk 数量，避免输出太长
            if chunk_index > 30:
                print("\n⚠️ 已达到 30 个 chunk，停止打印详细结构...")
                break
                
    except Exception as e:
        print(f"\n❌ 错误：{e}")
        import traceback
        traceback.print_exc()
    
    # 汇总统计
    print_separator("统计汇总")
    print(f"\n📊 总共收到 {len(all_chunks)} 个 chunk")
    
    # 统计 event_type 分布
    event_counts: dict[str, int] = {}
    for event_type, _ in all_chunks:
        event_counts[event_type] = event_counts.get(event_type, 0) + 1
    
    print(f"\n📈 Event Type 分布:")
    for event_type, count in event_counts.items():
        print(f"  - {event_type}: {count} 个")
    
    # 打印最后 5 个 chunk 的结构
    if len(all_chunks) > 5:
        print_separator("最后 5 个 Chunk 的结构")
        for i, (event_type, chunk) in enumerate(all_chunks[-5:]):
            print_chunk_structure(event_type, chunk, len(all_chunks) - 5 + i)
    
    # 保存完整数据到文件
    output_file = "test_chunk_data.json"
    print(f"\n💾 正在保存完整 chunk 数据到 {output_file}...")
    
    serializable_chunks = []
    for event_type, chunk in all_chunks:
        chunk_data = {
            "event_type": event_type,
            "chunk_type": str(type(chunk)),
        }
        
        if event_type == "messages":
            if isinstance(chunk, tuple) and len(chunk) == 2:
                msg_chunk, meta = chunk
                chunk_data["message_type"] = str(type(msg_chunk))
                chunk_data["metadata"] = str(meta)
                if isinstance(msg_chunk, AIMessageChunk):
                    chunk_data["content"] = msg_chunk.content
                    chunk_data["content_length"] = len(msg_chunk.content)
                    chunk_data["tool_calls"] = msg_chunk.tool_calls
                    chunk_data["additional_kwargs"] = str(msg_chunk.additional_kwargs)
        elif event_type == "updates":
            if isinstance(chunk, dict):
                chunk_data["keys"] = list(chunk.keys())
                chunk_data["roles"] = {}
                for role, role_data in chunk.items():
                    role_info = {"type": str(type(role_data))}
                    if isinstance(role_data, dict):
                        role_info["data_keys"] = list(role_data.keys())
                        messages = role_data.get('messages', [])
                        role_info["message_count"] = len(messages)
                        role_info["messages"] = []
                        for msg in messages:
                            msg_info = {"type": str(type(msg))}
                            if hasattr(msg, 'content'):
                                msg_info["content"] = msg.content[:200] if len(msg.content) > 200 else msg.content
                            if hasattr(msg, 'tool_calls'):
                                msg_info["tool_calls"] = msg.tool_calls
                            if hasattr(msg, 'tool_call_id'):
                                msg_info["tool_call_id"] = msg.tool_call_id
                            role_info["messages"].append(msg_info)
                    chunk_data["roles"][role] = role_info
        
        serializable_chunks.append(chunk_data)
    
    try:
        with open(output_file, 'w', encoding='utf-8') as f:
            json.dump(
                {
                    "total_chunks": len(all_chunks),
                    "event_counts": event_counts,
                    "chunks": serializable_chunks,
                },
                f,
                ensure_ascii=False,
                indent=2,
            )
        print(f"✅ 数据已保存到 {output_file}")
    except Exception as e:
        print(f"❌ 保存失败：{e}")
    
    print("\n✨ 测试完成！")


async def main() -> None:
    """主函数。"""
    await test_chunk_structure()


if __name__ == "__main__":
    asyncio.run(main())
