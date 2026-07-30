# ADR 006：Client-Server 分离评估与选型

- 日期：2026-07-29
- 状态：已采纳（P2 T2.4，代码交付，实时连接已于云端 Linux 验证通过）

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
- 实时连接与端到端对话已在云端 Linux 验证通过：常驻 `langgraph dev`
  （`--allow-blocking --no-reload`）+ `RemoteAgentClient` + 真实 LLM + 工具执行
  全链路，`tests/test_remote_client.py`（7 项）与 `tests/test_e2e_chat.py`（5 项）
  全量通过（2026-07-30，阿里云新加坡 Linux 4C/8G）。

## 云端验证补记（2026-07-30）

落地时对 server/client 做了三处必要修复（均在 P2 直接依赖模块内）：

- `server/langgraph_server.py`：默认追加 `--allow-blocking`（图工厂同步读配置/
  记忆，blockbuster 否则拦截）与 `--no-reload`（避免 checkpoint/日志写入触发
  watchfiles 中途重启，中断进行中的请求流）。
- `client/remote_client.py`：改用 `langgraph_sdk` 阻塞式 `runs.wait` 完成
  invoke/resume（`RemoteGraph` 的 SSE join 在常驻场景下会响应错位/悬挂）；
  非 UUID 会话名经 uuid5 归一化为线程 id；`if_exists='raise'` + 捕获
  `ConflictError` 复用已存在线程（`do_nothing` 会因回传含 `AIMessage` 的线程
  state 序列化失败而 500）。
- 新增 `RemoteAgentClient.resume()`：对齐 TUI 的 `Command(resume=answer)`，
  处理工具确认 `__interrupt__` 的 HITL 续跑。
