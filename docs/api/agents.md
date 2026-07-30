# API：Agent 构建

源码：`src/mini_opencode/agents/`

## 构建入口（`coding_agent.py`）
- `create_agent(profile, session, *, plugin_tools=None, checkpointer=None,
  session_manager=None, custom_middleware=None, **kwargs)` — 从静态 profile +
  运行时 session 构建 agent。组装流程见 [profiles.md](./profiles.md)。
- `create_coding_agent(...)` — 向后兼容入口（由 agent_mode 构建 profile+session）；
  `tiered_memory` 参数已弃用（接受但忽略，发 DeprecationWarning）
- `TOOL_MAP` — 内置工具名 → 工具对象注册表

## 状态（`state.py`）
- `CodingAgentState(AgentState)` — `messages` 使用
  `DeltaChannel(_messages_delta_reducer, snapshot_frequency=50)`（O(N) checkpoint）；
  字段：`todos`、`memory_context`、`user_id`、`plan`
- `MultiAgentState(CodingAgentState)` — Supervisor-Worker 协调字段 + `create_initial()`

## 运行模式
- 单 Agent（默认）：`coding_agent` 直接处理
- Subagents：Supervisor 调度 PLANNER/EXPLORE/CODER/TESTER/DEBUGGER，内部 Plan-Code-
  Test-Fix 编排（`subagents/`）。DAG 独立模式已废弃移除。

## TUI 控制器（`cli/controllers/`）
- `AgentController` — 核心编排器（门面）
- 委托：`streaming_handler` / `tool_call_handler` / `command_controller` /
  `suggestion_controller` / `model_switcher`（模式/模型切换）/ `error_handler`（异常分类）

## 意图与规划
- `intent/`：`ToolIntentClassifier`（工具安全分级）、`RequestIntentRouter`（关键词路由）
- `planning/`：`Plan`/`plan_manager`/`reflection`
