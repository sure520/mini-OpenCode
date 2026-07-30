# ADR 006：Client-Server 分离评估与选型

- 日期：2026-07-29
- 状态：已采纳（P2 T2.4，代码交付，实时连接待云端验证）

## 上下文

TUI 客户端与 Agent 当前在同进程运行。为支持远程 Agent、多客户端与资源隔离，
需评估 Client-Server 解耦方案。

## 决策

复用 LangGraph Server + `RemoteGraph`（对齐 deepagents code：spawn `langgraph dev`
子进程 + RemoteGraph 走 API server），**不自研 FastAPI**：

- `server/langgraph_server.py`：`LangGraphServer` 管理 `langgraph dev` 子进程
  （启动/HTTP 就绪探测/停止状态机，超时 kill 兜底）。
- `client/remote_client.py`：`RemoteAgentClient` 封装 `RemoteGraph` 的
  invoke/stream，装配 thread_id 配置。

## 备选方案

- **自研 FastAPI + WebSocket 服务**：被否决——重复造轮子，且 LangGraph Server 已
  提供 checkpoint/thread/流式的成熟能力，项目已有 `langgraph.json`/`make dev` 基础。

## 后果

- 进程管理与客户端封装完成并单测覆盖（`tests/test_client_server.py`）。
- 实时连接与端到端对话需常驻 `langgraph dev`（≈0.5~1GB 内存），标注为 ☁️ 云端
  遗留，在云端 Linux 验证。
