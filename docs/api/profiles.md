---
creat_time:2026/7/30
update_time:2026/7/30
---
# API：Profile 系统（三维）

## AgentProfile（`agents/profile.py`）
角色定义。字段：`name`、`agent_mode`、`tool_names`、`prompt_template`、
`permission_mode`、`reflection_enabled`、`retrieval`、`context`。
- `get_profile(name) -> AgentProfile`（未知名降级为 coding）
- 内置：`coding` / `debugger` / `tester` / `manager`

## HarnessProfile（`agents/profile.py`）
运行时行为（模型构造后生效）。字段：`base_system_prompt`、`system_prompt_suffix`、
`tool_description_overrides`、`excluded_tools`、`excluded_middleware`、`extra_middleware`。
- `apply_prompt(base)`、`materialize_extra_middleware()`、`excluded_middleware_names()`
- `HarnessProfileConfig` — 声明式子集（`to_dict`/`from_dict`/`to_harness_profile`）
- 注册表：`register_harness_profile(key, profile)`、`resolve_harness_profile(spec)`
  （`provider:model` > `provider` > `default`）、`merge_harness_profiles(base, override)`
- `normalize_model_spec(model_name, provider=None)` — `a/b` → `a:b`
- 必需脚手架（`ToolGuardMiddleware`）禁止经 `excluded_middleware` 剔除

## ProviderProfile（`models/provider_profile.py`）
模型构造参数。字段：`init_kwargs`、`pre_init`、`init_kwargs_factory`。
- 注册表：`register_provider_profile(key, profile)`、`get_provider_profile(spec)`、
  `merge_provider_profiles(base, override)`
- `apply_provider_profile(spec, kwargs=None, *, run_pre_init=True)` — 组合 lookup +
  pre_init + kwargs 合并（调用方 kwargs 最高优先级），已接入 `init_chat_model`

## 插件发现（`profiles/discovery.py`）
- entry points 组：`mini_opencode.provider_profiles`、`mini_opencode.harness_profiles`
- `load_profiles_from_entrypoints()` — 扫描并调用零参注册 callable（失败隔离）
- `register_builtin_profiles()` — 内置 OpenAI/OpenRouter
- `initialize_profiles(*, force=False)` — 内置 → entry points → config 三段引导（幂等）
- `profiles/keys.py::validate_profile_key(key)` — key 校验（打破循环导入）

## 组装流程（`agents/coding_agent.py::create_agent`）
1. `initialize_profiles()` 引导 → 2. 构造模型（ProviderProfile 经 `init_chat_model`）
→ 3. `resolve_harness_profile(spec)` → 4. prompt overlay + 工具排除/描述覆盖
→ 5. harness `extra_middleware` 并入 `build_middleware_stack` → 6. 按名单过滤全栈
