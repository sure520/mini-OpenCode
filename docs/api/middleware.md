---
creat_time:2026/7/30
update_time:2026/7/30
---
# API：中间件系统

源码：`src/mini_opencode/agents/middleware/`

## 组装（`stack.py`）
- `build_middleware_stack(core_mws, custom_mws=(), tail_mws=())` — 三段式组装：
  Base → 用户中间件（按 `type().__name__` 同名替换 / 追加）→ Tail。无 priority 排序。
- `collect_middleware_tools(middleware)` — 收集中间件经 `tools` 属性贡献的工具。

### 增量生命周期钩子（P2 T2.1）
- `dispatch_on_error(middleware, error, context)` — 调用实现 `on_error` 的中间件
- `dispatch_on_context_overflow(middleware, token_count, limit)` — 调用实现
  `on_context_overflow` 的中间件
- 工具拦截沿用 LangChain 标准 `awrap_tool_call`（ToolGuard/ToolResultOffload 已用）

## 内置中间件

| 类 | 文件 | 职责 |
|----|------|------|
| `MemoryMiddleware` | `memory_middleware.py` | 记忆预取/注入/同步；`state_schema=MemoryState` 贡献 `memory_context`；`on_context_overflow` 预警 |
| `MessageValidationMiddleware` | `message_validation.py` | 修复不完整 tool_call 序列（`awrap_model_call`） |
| `ReflectionMiddleware` | `reflection_middleware.py` | 任务后反思写入长期记忆 |
| `ToolGuardMiddleware` | `tool_guard.py` | 工具权限分级 + HITL（必需脚手架，禁止排除） |
| `ToolResultOffloadMiddleware` | `tool_result_offload.py` | 过大工具结果卸载 |

## 共享函数
- `fix_incomplete_tool_calls(messages)` — 供 subagents/agent_controller 复用
- `register_builtin_policies(governor)` / `is_offload_enabled()`
