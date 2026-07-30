---
creat_time:2026/7/30
update_time:2026/7/30
---
# P2 架构演进与扩展性 — 完成记录

> 计划文档：`docs/dev-plan/P2_架构演进与扩展性.md` ｜ 完成日期：2026-07-29

## 任务完成情况

| 任务 | 状态 | 说明 |
|------|------|------|
| T2.1 扩展中间件生命周期钩子 | ✅ | on_error / on_context_overflow 增量钩子 + 分发函数 |
| T2.2 Profile 插件系统 | ✅ | entry points 发现 + 内置 Profile 注册 + config 覆盖 |
| T2.3 多沙箱提供商支持 | ✅ | 沙箱提供商注册表（Docker 内置，Modal/Daytona 扩展点） |
| T2.4 Client-Server 分离（可选） | ✅ 代码交付 | LangGraphServer 进程管理 + RemoteAgentClient；实时连接为云端遗留 |

## T2.1 扩展中间件生命周期钩子

- `agents/middleware/stack.py`：新增 `dispatch_on_error` / `dispatch_on_context_overflow`，通过 duck-typing 选择性调用实现了对应钩子的中间件，单钩子异常不中断分发
- `memory_middleware.py`：`MemoryMiddleware.on_context_overflow` 输出上下文压力预警面包屑
- 工具拦截沿用 LangChain 标准 `awrap_tool_call`（ToolGuard/ToolResultOffload 已在用），**不新增** before/after_tool_call，避免重复造轮子

## T2.2 Profile 插件系统

- `profiles/discovery.py`：`load_profiles_from_entrypoints`（扫描 `mini_opencode.provider_profiles` / `mini_opencode.harness_profiles` 两个 group，逐个调用零参注册 callable，单插件失败隔离）、`register_builtin_profiles`（OpenAI Responses API + OpenRouter 头，兑现 P1 遗留项1）、`initialize_profiles`（内置→entry points→config 三段引导，幂等）
- `pyproject.toml`：声明两个 entry points group
- `coding_agent.py`：`create_agent` 首次构造时 `initialize_profiles()` 引导

## T2.3 多沙箱提供商支持

- `backends/sandbox.py`：新增提供商注册表 `register_sandbox_provider` / `available_sandbox_providers` / `create_sandbox_backend`（provider 名 → 工厂）；Docker 作为内置 provider 注册；未知 provider 报错并列出可用项
- `SandboxBackendProtocol` 继承 `BackendProtocol` 关系经测试验证（P0 已定义，本任务直接引用未重复定义）
- Modal/Daytona 为未来扩展点（注册即可用，无需改动核心）

## T2.4 Client-Server 分离（可选，代码交付）

- `server/langgraph_server.py`：`LangGraphServer` 管理 `langgraph dev` 子进程（启动/HTTP 就绪探测/停止的完整状态机，超时 kill 兜底）
- `client/remote_client.py`：`RemoteAgentClient` 封装 `RemoteGraph` 的 invoke/stream（thread_id 配置装配）
- 复用 LangGraph Server + RemoteGraph（对齐 deepagents），非自研 FastAPI

## 验收结果

| 标准 | 结果 |
|------|------|
| 全量测试（排除 integration/langsmith） | ✅ 1384 passed, 33 skipped, 0 failed |
| 新增测试 | 15（middleware hooks）+ 12（profile entrypoints）+ 8（sandbox providers）+ 12（client-server）= 47 用例 |
| ruff（P2 改动范围） | ✅ 0 错误 |
| mypy（新增模块） | ✅ 0 错误 |
| 中间件增量钩子可扩展 | ✅ on_error / on_context_overflow + 分发 |
| Profile 插件可发现 | ✅ entry points 注册 + 自动发现 + config 覆盖 |
| 沙箱协议继承正确 | ✅ SandboxBackendProtocol 是 BackendProtocol 子类型 |

## 遗留事项（☁️ 云端）

1. **T2.4 实时连接与 E2E**：`LangGraphServer` 真实启动 `langgraph dev`（常驻 ≈0.5~1GB 内存）+ `RemoteGraph` 端到端对话，需在云端 Linux 执行；本地仅完成进程管理状态机与客户端封装的单元测试。
2. **多沙箱真实执行**：Docker 沙箱全量文件/命令测试需云端 Linux（Docker 原生）；本地仅 mock 单测（沿用 P0 约定）。
