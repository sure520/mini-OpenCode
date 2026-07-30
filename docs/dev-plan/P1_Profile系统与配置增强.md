---
creat_time:2026/7/28
update_time:2026/7/29
---
# P1：Profile 系统与配置增强

> **优先级**：高 | **预计周期**：2 周 | **前置依赖**：P0 中间件架构标准化

## 阶段目标

在 P0 中间件标准化的基础上，构建完整的 Profile 系统（按模型/提供商定制智能体行为），增强配置系统（TOML + 分层配置），并清理记忆系统双轨并存问题。

## 任务总览

| # | 任务 | 预计时间 | 杠杆效应 |
|---|------|----------|----------|
| T1.1 | Profile 系统增强 | 4 天 | ★★★★ |
| T1.2 | 配置系统增强 | 3 天 | ★★★ |
| T1.3 | 记忆系统清理 | 3 天 | ★★★★ |

---

## T1.1：Profile 系统增强

### 目标

在现有 `AgentProfile`（按角色定义工具集/提示词/策略）的基础上，新增 `HarnessProfile`（按模型定制运行时行为：prompt 组装、中间件增量/排除、工具可见性）和 `ProviderProfile`（按提供商定制 `init_chat_model` 构造参数），实现三维 Profile 体系。

### 现状分析

当前 `AgentProfile`（`src/mini_opencode/agents/profile.py`）已具备：
- `name`、`agent_mode`、`tool_names` — 角色定义
- `prompt_template`、`permission_mode` — 策略配置
- `RetrievalConfig`、`ContextConfig` — 检索/上下文策略

缺失：
- 无法按模型定制运行时行为（HarnessProfile：extra_middleware + excluded_middleware 增量/排除语义）
- 无法按提供商定制 `init_chat_model` 构造参数（ProviderProfile：init_kwargs、pre_init、init_kwargs_factory）

### 技术实现要点

#### 1. HarnessProfile — 按模型定制运行时行为

HarnessProfile 控制智能体**运行时行为**——prompt 组装、工具可见性、中间件增减、默认子智能体配置。
所有 concern 都在 `create_deep_agent` 构建模型**之后**生效，与 ProviderProfile（模型构造阶段）正交。

**关键设计：双类区分**

| 类 | 用途 | 可序列化 |
|---|---|---|
| `HarnessProfileConfig` | 文件配置（YAML/JSON），仅含可声明式字段 | ✅ `to_dict` / `from_dict` |
| `HarnessProfile` | 运行时完整配置，含 `extra_middleware` 实例/factory | ❌ `extra_middleware` 不可序列化 |

```python
# src/mini_opencode/agents/profile.py（扩展）

@dataclass(frozen=True)
class HarnessProfileConfig:
    """文件友好的 HarnessProfile 声明式子集。

    仅包含可从 YAML/JSON 加载的字段。
    """
    base_system_prompt: str | None = None
    system_prompt_suffix: str | None = None
    tool_description_overrides: Mapping[str, str] = field(default_factory=dict)
    excluded_tools: frozenset[str] = frozenset()
    excluded_middleware: frozenset[str] = frozenset()
    general_purpose_subagent: GeneralPurposeSubagentProfile | None = None


@dataclass(frozen=True)
class HarnessProfile:
    """运行时配置，控制智能体行为。

    - extra_middleware：增量追加中间件（实例或 factory）
    - excluded_middleware：按名称/类排除中间件
    - 二者组合实现增量/排除语义，而非硬编码名单
    """
    base_system_prompt: str | None = None
    system_prompt_suffix: str | None = None
    tool_description_overrides: Mapping[str, str] = field(default_factory=dict)
    excluded_tools: frozenset[str] = frozenset()
    # 增量/排除语义：而非 middleware_names 硬编码名单
    extra_middleware: Sequence[AgentMiddleware] | Callable[[], Sequence[AgentMiddleware]] = ()
    excluded_middleware: frozenset[type[AgentMiddleware] | str] = frozenset()
    general_purpose_subagent: GeneralPurposeSubagentProfile | None = None
```

```python
# HarnessProfile 示例（按具体模型定义）

sonnet_harness = HarnessProfile(
    system_prompt_suffix="Respond in under 100 words.",
    excluded_middleware=frozenset({"SummarizationMiddleware"}),
)
```

#### 2. ProviderProfile — 按提供商定制模型构造参数

ProviderProfile **仅**控制 `init_chat_model` 的构造参数——职责边界：
"shape how the model is built belong in ProviderProfile; shape how the agent runs belong in HarnessProfile"。

**不包含**的内容（属于 HarnessProfile 或中间件层）：
- ~~`supports_prompt_caching`~~ — prompt caching 是 tail 层无条件挂载的中间件（非匹配模型时 no-op）
- ~~`token_count_factor`~~ — token 计数由 tracker 中间件处理
- ~~`supports_streaming`~~、~~`max_output_tokens`~~ — 属于运行时参数，由 HarnessProfile 或调用方控制

```python
# src/mini_opencode/models/provider_profile.py

@dataclass(frozen=True)
class ProviderProfile:
    """模型构造阶段的声明式配置。

    - init_kwargs：转发给 init_chat_model 的静态构造参数
    - pre_init：模型构造前的副作用（如版本检查、header 注入）
    - init_kwargs_factory：运行时动态参数（如从环境变量读取 base_url）
    """
    # 静态构造参数，转发给 init_chat_model
    init_kwargs: Mapping[str, Any] = field(default_factory=dict)
    # 构造前副作用 callable（如 minimum-version 检查）
    pre_init: Callable[[str], None] | None = None
    # 动态参数 factory（运行时从环境变量等派生）
    init_kwargs_factory: Callable[[], dict[str, Any]] | None = None


# ProviderProfile 示例

openai_profile = ProviderProfile(init_kwargs={"use_responses_api": True})

openrouter_profile = ProviderProfile(
    pre_init=_check_openrouter_version,  # minimum-version 检查
    init_kwargs_factory=lambda: {
        "base_url": os.environ.get("OPENROUTER_BASE_URL"),
        "default_headers": {"X-App-Title": "mini-OpenCode"},
    },
)
```

#### 3. Profile 注册表 — 按模型自动匹配运行时行为

Dataclass 定义只是配置的数据结构，**注册表**才是运行时查找的核心机制。参考 deepagents 的实现（`libs/deepagents/deepagents/profiles/harness/harness_profiles.py` 和 `libs/deepagents/deepagents/profiles/provider/provider_profiles.py`），每个 Profile 以 `"provider"` 或 `"provider:model"` 为 key 注册到全局注册表，智能体在构造时根据当前模型自动查找匹配的 Profile。

> **核心机制**：deepagents 正是靠 `provider:model` key 查找实现「换模型自动换 profile」——切换模型后无需手动调整运行时配置，注册表自动匹配。

```python
# src/mini_opencode/agents/profile.py（扩展）— HarnessProfile 注册表

# 全局注册表：key → HarnessProfile
# key 格式："provider" 或 "provider:model"
# 例如 "anthropic" 匹配所有 Anthropic 模型，"anthropic:claude-sonnet-4-20250514" 精确匹配
_HARNESS_REGISTRY: dict[str, HarnessProfile] = {}


def register_harness_profile(key: str, profile: HarnessProfile) -> None:
    """注册 HarnessProfile 到全局注册表。

    Args:
        key: "provider" 或 "provider:model"（如 "anthropic:claude-sonnet-4-20250514"）。
        profile: 要注册的 HarnessProfile 实例。
    """
    _HARNESS_REGISTRY[key] = profile


def resolve_harness_profile(model_name: str) -> HarnessProfile:
    """按模型名自动匹配 HarnessProfile。

    匹配优先级："provider:model" 精确匹配 > "provider" 通配 > 默认。
    """
    # 1. 精确匹配 "provider:model"
    if model_name in _HARNESS_REGISTRY:
        return _HARNESS_REGISTRY[model_name]
    # 2. 通配匹配 "provider"
    provider = model_name.split(":")[0] if ":" in model_name else model_name.split("/")[0]
    if provider in _HARNESS_REGISTRY:
        return _HARNESS_REGISTRY[provider]
    # 3. 默认
    return _HARNESS_REGISTRY.get("default", HarnessProfile())
```

```python
# src/mini_opencode/models/provider_profile.py（扩展）— ProviderProfile 注册表

_PROVIDER_REGISTRY: dict[str, ProviderProfile] = {}


def register_provider_profile(key: str, profile: ProviderProfile) -> None:
    """注册 ProviderProfile 到全局注册表。

    Args:
        key: "provider" 或 "provider:model"（如 "openai:gpt-5.4"）。
        profile: 要注册的 ProviderProfile 实例。
    """
    _PROVIDER_REGISTRY[key] = profile


def resolve_provider_profile(model_name: str) -> ProviderProfile:
    """按模型名自动匹配 ProviderProfile。匹配逻辑同 HarnessProfile。"""
    if model_name in _PROVIDER_REGISTRY:
        return _PROVIDER_REGISTRY[model_name]
    provider = model_name.split(":")[0] if ":" in model_name else model_name.split("/")[0]
    if provider in _PROVIDER_REGISTRY:
        return _PROVIDER_REGISTRY[provider]
    return _PROVIDER_REGISTRY.get("default", ProviderProfile())
```

```python
# 内置 Profile 注册示例（应用启动时执行）

register_harness_profile(
    "anthropic",
    HarnessProfile(
        system_prompt_suffix="Respond in under 100 words.",
        excluded_middleware=frozenset({"SummarizationMiddleware"}),
    ),
)

register_provider_profile(
    "openai",
    ProviderProfile(init_kwargs={"use_responses_api": True}),
)

register_provider_profile(
    "openrouter",
    ProviderProfile(
        pre_init=_check_openrouter_version,
        init_kwargs_factory=lambda: {
            "base_url": os.environ.get("OPENROUTER_BASE_URL"),
            "default_headers": {"X-App-Title": "mini-OpenCode"},
        },
    ),
)
```

> **参考 deepagents 源码**：
> - `libs/deepagents/deepagents/profiles/harness/harness_profiles.py` — 内置 HarnessProfile 注册
> - `libs/deepagents/deepagents/profiles/provider/provider_profiles.py` — 内置 ProviderProfile 注册
>
> deepagents 的 `create_deep_agent()` 在构造模型后，通过 `resolve_harness_profile(model_name)` 自动查找匹配的 HarnessProfile，实现「换模型自动换运行时行为」。mini-OpenCode 对齐此机制。

#### 4. 与 config.yaml 集成

```yaml
# config.yaml 示例

agent:
  profile: coding          # AgentProfile（角色定义）
  # harness 不再全局单选——由注册表按模型自动匹配
  # 如需覆盖，可指定特定模型的 harness：
  # harness_overrides:
  #   "anthropic:claude-sonnet-4-20250514": custom_sonnet

providers:
  openai:
    api_key: ${OPENAI_API_KEY}
  anthropic:
    api_key: ${ANTHROPIC_API_KEY}
  openrouter:
    api_key: ${OPENROUTER_API_KEY}

# HarnessProfile 可通过 YAML 文件声明式配置（HarnessProfileConfig）
```

#### 5. Profile 组装流程

```python
# 在 coding_agent.py 中
def create_agent(profile, session, ...):
    # 1. 获取 AgentProfile（角色定义）
    # 2. 构造模型：ProviderProfile 控制 init_chat_model 参数
    #    - 通过 resolve_provider_profile(model_name) 自动匹配
    #    - 执行 pre_init 副作用（如版本检查）
    #    - 合并 init_kwargs + init_kwargs_factory 输出
    #    - 调用 init_chat_model(**merged_kwargs)
    model = resolve_model(model_spec)  # 内部使用 resolve_provider_profile()
    # 3. 通过 resolve_harness_profile(model_name) 按模型自动匹配运行时行为
    #    （不再依赖 config.yaml 全局单选，注册表自动匹配）
    harness = resolve_harness_profile(model_name)
    # 4. 组装中间件栈：默认栈 + extra_middleware - excluded_middleware
    #    prompt caching 作为 tail 层无条件挂载（非匹配模型时 no-op）
    stack = build_middleware_stack(harness)
    # 5. 应用工具过滤（excluded_tools）
    tools = resolve_tools(profile, harness)
```

### 涉及文件

| 文件 | 操作 | 说明 |
|------|------|------|
| `src/mini_opencode/agents/profile.py` | 修改 | 新增 `HarnessProfile`、`HarnessProfileConfig` + 注册表（`register_harness_profile` / `resolve_harness_profile`） |
| `src/mini_opencode/models/provider_profile.py` | **新增** | `ProviderProfile` + 注册表（`register_provider_profile` / `resolve_provider_profile`） |
| `src/mini_opencode/models/__init__.py` | 修改 | 导出新模块 |
| `src/mini_opencode/agents/coding_agent.py` | 修改 | 使用三维 Profile 组装 |
| `src/mini_opencode/config/settings.py` | 修改 | 支持 harness/provider 配置 |
| `config.yaml` | 修改 | 新增 harness/provider 配置项 |

### 测试要求

- [ ] `test_harness_profile.py`：HarnessProfile extra/excluded_middleware 增量排除、merge 语义、注册表查找（精确匹配 / provider 通配 / 默认降级）
- [ ] `test_provider_profile.py`：ProviderProfile init_kwargs 合并、pre_init 调用、factory 动态参数、注册表查找
- [ ] `test_profile_integration.py`：三维 Profile 联合组装完整流程（含按模型自动匹配）
- [ ] 现有 `test_agent_profile.py` 通过

### 预计时间

4 天（1.5 天 HarnessProfile + 1 天 ProviderProfile + 0.5 天集成 + 1 天测试）

---

## T1.2：配置系统增强

### 目标

支持 TOML 配置格式，实现分层配置（用户级 → 项目级 → 运行时），增强配置验证。

### 现状分析

当前配置系统：
- `config.yaml` — 单一 YAML 文件
- `get_config_section()` — 读取配置段
- 无分层合并机制
- 无配置验证

### 技术实现要点

#### 1. 支持 TOML 格式

```python
# src/mini_opencode/config/loader.py（扩展）

import tomllib
import yaml
from pathlib import Path

SUPPORTED_FORMATS = {".yaml", ".yml", ".toml"}

def load_config(path: Path) -> dict[str, Any]:
    """加载配置文件，支持 YAML 和 TOML。"""
    suffix = path.suffix.lower()
    if suffix == ".toml":
        with open(path, "rb") as f:
            return tomllib.load(f)
    elif suffix in (".yaml", ".yml"):
        with open(path) as f:
            return yaml.safe_load(f)
    raise ValueError(f"Unsupported config format: {suffix}")
```

#### 2. 分层配置合并

```python
# 分层配置合并
# 优先级从低到高：
# 1. 默认值
# 2. 用户级配置（~/.mini-opencode/config.yaml 或 config.toml）
# 3. 项目级配置（./config.yaml 或 config.toml）
# 4. 环境变量（MINI_OPENCODE_ 前缀）
# 5. 运行时 CLI 参数

class ConfigMerger:
    """分层配置合并器。"""

    def __init__(self) -> None:
        self._layers: list[dict[str, Any]] = []

    def add_layer(self, config: dict[str, Any], priority: int) -> None:
        """添加配置层，priority 越高越优先。"""
        self._layers.append((priority, config))

    def merge(self) -> dict[str, Any]:
        """合并所有层，返回最终配置。"""
        result: dict[str, Any] = {}
        for _, layer in sorted(self._layers, key=lambda x: x[0]):
            result = deep_merge(result, layer)
        return result

def deep_merge(base: dict, override: dict) -> dict:
    """递归合并字典，override 优先。"""
    result = base.copy()
    for key, value in override.items():
        if key in result and isinstance(result[key], dict) and isinstance(value, dict):
            result[key] = deep_merge(result[key], value)
        else:
            result[key] = value
    return result
```

#### 3. 配置验证（pydantic-settings）

```python
# src/mini_opencode/config/schema.py

from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings

class AgentConfig(BaseModel):
    """Agent 配置段验证。"""
    profile: str = "coding"
    harness: str = "default"
    permission_mode: str = "ask_sensitive"
    reflection_enabled: bool = True

class ToolsConfig(BaseModel):
    """工具配置段验证。"""
    enabled: list[str] | None = None
    mcp_enabled: bool = True

class AppConfig(BaseSettings):
    """完整应用配置验证。"""
    agent: AgentConfig = Field(default_factory=AgentConfig)
    tools: ToolsConfig = Field(default_factory=ToolsConfig)

    class Config:
        env_prefix = "MINI_OPENCODE_"
```

### 涉及文件

| 文件 | 操作 | 说明 |
|------|------|------|
| `src/mini_opencode/config/loader.py` | 修改 | 支持 TOML、分层合并 |
| `src/mini_opencode/config/schema.py` | **新增** | pydantic-settings 验证 |
| `src/mini_opencode/config/settings.py` | 修改 | 集成分层配置 |
| `config.example.toml` | **新增** | TOML 配置示例 |

### 测试要求

- [ ] `test_config_toml.py`：TOML 加载正确性
- [ ] `test_config_merge.py`：分层合并逻辑（优先级、递归合并）
- [ ] `test_config_validation.py`：pydantic-settings 验证
- [ ] 现有配置相关测试通过

### 预计时间

3 天（1 天 TOML + 分层合并 + 1 天验证 + 1 天测试）

---

## T1.3：记忆系统清理

### 目标

统一 `MemoryManager` 和 `TieredMemoryManager` 双轨并存问题，引入文件级记忆方案（AGENTS.md 方案，零外部依赖）。

### 现状分析

- `MemoryManager`（`services/memory/manager.py`，420 行）— 新架构，Provider 模式
- `TieredMemoryManager`（`services/memory/tiered_memory.py`，773 行）— 旧架构，分层记忆
- 两者在 `create_coding_agent()` 中都被接受，存在 API 混乱
- 外部依赖重（Neo4j + Qdrant + Mem0），个人项目维护成本高

### 技术实现要点

#### 1. 统一记忆管理器

```python
# 策略：保留 MemoryManager 作为统一入口
# TieredMemoryManager 的功能迁移到 MemoryManager 的 Provider 体系中

# 迁移映射：
# TieredMemoryManager.short_term  → SessionProvider（已有）
# TieredMemoryManager.long_term   → Mem0Provider（已有）
# TieredMemoryManager.semantic    → QdrantProvider（已有）
# TieredMemoryManager.episodic    → 合并到 SessionProvider

# 步骤：
# 1. 确认 TieredMemoryManager 的所有功能在 MemoryManager 中有对应
# 2. 将 TieredMemoryManager 标记为 deprecated
# 3. 更新所有调用点使用 MemoryManager
# 4. 在后续版本移除 TieredMemoryManager
```

#### 2. 文件级记忆方案（AGENTS.md）

```python
# src/mini_opencode/services/memory/agents_md_provider.py

class AgentsMdProvider(MemoryProvider):
    """基于 AGENTS.md 文件的零依赖记忆方案。

    - 存储格式：标准 Markdown
    - 存储位置：
      - 用户级：~/.mini-opencode/AGENTS.md
      - 项目级：.mini-opencode/AGENTS.md 或 AGENTS.md
    - 加载机制：before_agent hook 通过 Backend 读取
    - 注入方式：wrap_model_call 注入 system prompt 的 <agent_memory> 标签
    - 更新方式：智能体通过 edit_file 工具直接修改文件
    """

    def __init__(self, backend: BackendProtocol, search_paths: list[str]) -> None:
        self._backend = backend
        self._paths = search_paths

    async def load(self) -> str:
        """加载 AGENTS.md 内容。"""
        for path in self._paths:
            if await self._backend.exists(path):
                content = await self._backend.read_file(path)
                return content.decode()
        return ""

    async def save(self, content: str) -> None:
        """保存记忆到 AGENTS.md。"""
        # 写入第一个可写路径
        await self._backend.write_file(
            self._paths[0], content.encode()
        )
```

#### 3. 记忆中间件适配

```python
# MemoryMiddleware 已支持通过 Pipeline 注入记忆
# 新增 AgentsMdProvider 作为 Pipeline 的一个 stage

# 在 coding_agent.py 中
if use_agents_md:
    agents_md_provider = AgentsMdProvider(
        backend=local_backend,
        search_paths=[
            str(Path(project.root_dir) / "AGENTS.md"),
            str(Path.home() / ".mini-opencode" / "AGENTS.md"),
        ],
    )
    # 注入到 context pipeline
```

#### 4. 清理 TieredMemoryManager 引用

```python
# 需要清理的引用点：
# 1. coding_agent.py — create_coding_agent() 的 tiered_memory 参数
# 2. agents/__init__.py — 导出
# 3. 相关测试文件
```

### 涉及文件

| 文件 | 操作 | 说明 |
|------|------|------|
| `src/mini_opencode/services/memory/agents_md_provider.py` | **新增** | AGENTS.md 记忆方案 |
| `src/mini_opencode/services/memory/manager.py` | 修改 | 确认功能完整性 |
| `src/mini_opencode/services/memory/tiered_memory.py` | 修改 | 标记 deprecated |
| `src/mini_opencode/services/memory/__init__.py` | 修改 | 更新导出 |
| `src/mini_opencode/agents/coding_agent.py` | 修改 | 清理 tiered_memory 引用 |
| `src/mini_opencode/agents/middleware/memory_middleware.py` | 修改 | 适配 AgentsMdProvider |

### 测试要求

- [ ] `test_agents_md_provider.py`：文件加载、保存、多路径搜索
- [ ] `test_memory_unified.py`：统一 MemoryManager 覆盖 TieredMemoryManager 所有场景
- [ ] 现有 `test_mem0_integration.py`、`test_tiered_memory.py` 通过或更新
- [ ] 回归测试：记忆注入到 system prompt 的完整流程

### 预计时间

3 天（1 天 AgentsMdProvider + 1 天清理迁移 + 1 天测试）

---

## 交付物清单

### 代码模块
- [ ] `agents/profile.py` — 新增 `HarnessProfile`、`HarnessProfileConfig` + 注册表
- [ ] `models/provider_profile.py` — 新增 `ProviderProfile` + 注册表
- [ ] `config/schema.py` — pydantic-settings 配置验证
- [ ] `services/memory/agents_md_provider.py` — AGENTS.md 记忆方案

### 重构模块
- [ ] `config/loader.py` — 支持 TOML + 分层合并
- [ ] `agents/coding_agent.py` — 三维 Profile 组装
- [ ] `services/memory/tiered_memory.py` — 标记 deprecated

### 测试用例
- [ ] HarnessProfile 测试 ≥ 10 个用例
- [ ] ProviderProfile 测试 ≥ 8 个用例
- [ ] 配置分层合并测试 ≥ 10 个用例
- [ ] AGENTS.md 记忆测试 ≥ 8 个用例

### 文档
- [ ] Profile 系统使用说明
- [ ] 配置系统迁移指南（YAML → TOML）

## 验收标准

| 标准 | 指标 | 验证方式 |
|------|------|----------|
| 三维 Profile 可用 | AgentProfile + HarnessProfile + ProviderProfile 联合组装，注册表按模型自动匹配 | 集成测试 |
| TOML 配置支持 | 可正确加载和合并 TOML 配置 | 单元测试 |
| 分层配置生效 | 用户级 → 项目级 → 环境变量 → CLI 正确合并 | 单元测试 |
| 配置验证 | 无效配置触发 pydantic 验证错误 | 单元测试 |
| 记忆系统统一 | TieredMemoryManager 标记 deprecated，MemoryManager 覆盖全部场景 | 代码审查 |
| AGENTS.md 记忆 | 零外部依赖的文件级记忆可用 | 集成测试 |
| 现有测试全部通过 | `pytest tests/` 0 failures | CI |
| 新增测试覆盖率 | ≥ 80% | `pytest --cov` |
