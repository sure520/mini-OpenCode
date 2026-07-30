---
creat_time:2026/7/30
update_time:2026/7/30
---
# P1 Profile 系统与配置增强 — 完成记录

> 计划文档：`docs/dev-plan/P1_Profile系统与配置增强.md` ｜ 完成日期：2026-07-29

## 任务完成情况

| 任务 | 状态 | 说明 |
|------|------|------|
| T1.1 Profile 系统增强 | ✅ | HarnessProfile + ProviderProfile + 双注册表，按模型自动匹配 |
| T1.2 配置系统增强 | ✅ | TOML 支持 + 分层合并 + pydantic 验证 |
| T1.3 记忆系统清理 | ✅ | AgentsMdProvider（零依赖）+ TieredMemoryManager 标记 deprecated |

## T1.1 Profile 系统增强

**新增/重构文件**：
- `agents/profile.py`：新增 `HarnessProfile`（运行时行为：prompt 覆盖、工具排除/描述覆盖、中间件增量 `extra_middleware`/排除 `excluded_middleware`）、`HarnessProfileConfig`（YAML/JSON 声明式子集，可 `to_dict`/`from_dict`/`to_harness_profile`）、注册表（`register_harness_profile`/`resolve_harness_profile`，`provider:model` 精确匹配 > `provider` 通配 > `default`）、`merge_harness_profiles`（标量override胜、集合union、中间件按类合并）、`normalize_model_spec`（`provider/model`→`provider:model`）
- `models/provider_profile.py`（新增）：`ProviderProfile`（`init_kwargs`/`pre_init`/`init_kwargs_factory`）+ 注册表 + `apply_provider_profile`（组合 lookup+pre_init+kwargs 合并，调用方 kwargs 最高优先级）
- `profiles/keys.py`（新增）：`validate_profile_key` 提取为独立模块，打破 agents↔models 循环导入
- `models/chat_model.py`：`init_chat_model` 构造点接入 `apply_provider_profile`
- `agents/coding_agent.py`：三维 Profile 组装——按模型 `resolve_harness_profile` → prompt overlay → 工具排除/描述覆盖 → harness `extra_middleware` 并入 `build_middleware_stack` → 按名单过滤全栈。工具描述覆盖用 `model_copy` 避免污染全局 TOOL_MAP 单例

**必需脚手架保护**：`ToolGuardMiddleware` 不允许经 `excluded_middleware` 剔除（构造期 ValueError），对齐 deepagents 的 scaffolding 拒绝语义。

## T1.2 配置系统增强

**新增文件**：
- `config/loader.py`：`load_config_file`（YAML/TOML 分派）、`deep_merge`、`ConfigMerger`（priority 分层）、`load_env_overrides`（`MINI_OPENCODE_` 前缀 + `__` 分隔嵌套 + YAML 标量解析）、`build_layered_config`（用户级 < 项目级 < 环境变量 < 运行时）
- `config/schema.py`：pydantic `AppConfig`（agent/tools/sandbox 关键段验证，其余段 `extra="allow"` 透传）、`validate_config`
- `config.example.toml`：TOML 配置示例

**集成**：`config.py` 主加载路径改为 `load_config_file` + `build_layered_config`，YAML/TOML 双格式 + 分层合并对既有 `get_config_section` 调用透明。

## T1.3 记忆系统清理

**新增文件**：
- `services/memory/agents_md_provider.py`：`AgentsMdProvider`（经 BackendProtocol 读写 AGENTS.md，注入 `<agent_memory>` 标签，写入前 `scan_memory_content` 安全扫描，多路径搜索项目级→用户级，写后缓存失效）

**统一与清理**：
- `MemoryManager.add_provider`：`agents_md` 与 `builtin` 同属"文件级零依赖 Provider"，不占用唯一外部 Provider 名额（Mem0/Local 仍受单外部限制）
- `session.py::build_memory_manager`：默认注册 AgentsMdProvider（`memory.agents_md.enabled` 开关，默认开启）
- `tiered_memory.py`：`TieredMemoryManager.__init__` 发出 `DeprecationWarning`
- `coding_agent.py`：`create_coding_agent(tiered_memory=...)` 参数弃用告警（接受但忽略）

## 验收结果

| 标准 | 结果 |
|------|------|
| 全量测试（排除 integration/langsmith） | ✅ 1345 passed, 33 skipped, 0 failed |
| 新增测试 | 24（harness）+ 22（provider）+ 8（profile 集成）+ 27（config 分层）+ 17（agents_md）= 98 用例 |
| ruff（P1 改动范围） | ✅ 0 错误 |
| mypy（新增模块） | ✅ 0 错误 |
| 三维 Profile 按模型自动匹配 | ✅ 集成测试验证 prompt/工具/中间件按模型切换 |
| TOML + 分层配置 | ✅ 用户级→项目级→环境变量→运行时优先级生效 |
| 记忆系统统一 | ✅ TieredMemoryManager deprecated，AgentsMdProvider 零依赖可用 |

## 遗留事项

1. **Profile 内置注册**：deepagents 内置了 anthropic/openai/openrouter 等 Provider/Harness Profile。本项目暂未预置内置 Profile（注册表为空时降级为默认无操作），内置 Profile 的声明式注册留待 P2 entry points 机制一并落地。
2. **记忆迁移长尾**：`TieredMemoryManager` 仅标记 deprecated，物理删除留待 P3 清理阶段（避免与其它进行中的记忆测试冲突）。
