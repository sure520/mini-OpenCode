# ADR 001：中间件接口标准化

- 日期：2026-07-29
- 状态：已采纳（P0 T0.1）

## 上下文

项目原有 5 个中间件虽已继承 LangChain `AgentMiddleware`，但未启用基类原生的
`tools` / `state_schema` 贡献能力，组装顺序硬编码在 `coding_agent.py`，且
`MessageValidation` 仍是独立函数而非中间件。对齐 deepagents「中间件即一切」
的设计需要统一接口与组装机制。

## 决策

1. 所有中间件直接使用 LangChain 标准 `AgentMiddleware`，**启用**基类已有的
   `state_schema`（类属性贡献状态）与 `tools`（实例属性贡献工具）能力，不发明
   新基类。
2. 新增 `build_middleware_stack()` 三段式组装：Base 层 → 用户中间件（按
   `type().__name__` 同名替换 / 追加）→ Tail 层。**不使用 priority 数字排序**，
   对齐 deepagents `_apply_custom_middleware`。
3. `fix_incomplete_tool_calls` 重构为 `MessageValidationMiddleware`，保留原函数
   供既有调用点（subagents/agent_controller）复用。

## 备选方案

- **自定义中间件基类 + priority 排序**：被否决——偏离 LangChain/deepagents 主流，
  维护成本高，且 priority 数字排序在中间件增删时脆弱。

## 后果

- 中间件可通过 `state_schema` 声明式贡献状态字段，`create_agent` 工厂自动合并。
- 用户/HarnessProfile 中间件通过统一机制注入（P1 `extra_middleware` 依赖此）。
- 组装顺序清晰可测（`tests/test_middleware_stack.py`）。
