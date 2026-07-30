# ADR 004：三维 Profile 系统

- 日期：2026-07-29
- 状态：已采纳（P1 T1.1）

## 上下文

原 `AgentProfile` 仅定义角色（工具集/提示词/策略），无法按模型/提供商定制运行时
行为与模型构造参数。对齐 deepagents 需要引入 Harness 与 Provider 两个正交维度。

## 决策

三维 Profile，职责边界严格分离：

- `AgentProfile`（原有）：角色定义（tool_names、prompt_template、permission）。
- `HarnessProfile`（新）：运行时行为——prompt 覆盖、工具排除/描述覆盖、中间件
  增量（`extra_middleware`）/排除（`excluded_middleware`）。「how the agent runs」。
- `ProviderProfile`（新）：模型构造参数——`init_kwargs` / `pre_init` /
  `init_kwargs_factory`。「how the model is built」。

两个新维度各有全局注册表，按 `provider:model` 精确匹配 > `provider` 通配 >
`default` 降级解析，切换模型时自动匹配（对齐 deepagents）。必需脚手架
（`ToolGuardMiddleware`）禁止经 `excluded_middleware` 剔除。

## 备选方案

- **将运行时与构造参数合并到单一 Profile**：被否决——两者生命周期不同（构造期
  vs 运行期），合并会造成职责混淆和字段膨胀。

## 后果

- 换模型自动换运行时行为/构造参数，无需手动调整。
- P2 entry points 插件注册的正是这两类 Profile（`profiles/discovery.py`）。
- 详见 `tests/test_harness_profile.py`、`test_provider_profile.py`、
  `test_profile_integration.py`。
