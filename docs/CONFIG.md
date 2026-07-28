---
title: mini-OpenCode 配置文档
created: 2026-07-23
updated: 2026-07-23
status: 稳定
---

# mini-OpenCode 配置文档

> 配置文件路径：项目根目录 `config.yaml`，可通过 `MINI_OPENCODE_CONFIG` 环境变量自定义路径。
> 所有 `$ENV_VAR` 格式的值在加载时自动展开为环境变量。

---

## 1. 模型配置（models）

### 1.1 模型网关（models.gateway）

LiteLLM Router 智能路由网关，支持按能力分流（文本/多模态），负载均衡与故障转移。

| 配置项 | 说明 / 可选值 |
|--------|-------------|
| `enabled` | `true` / `false` — 启用后使用 `model_pool`，禁用后使用 `chat_model` |
| `strategy` | 路由策略：`simple-shuffle` \| `latency-based-routing` \| `cost-based-routing` |
| `retry_config.max_retries` | 最大重试次数（默认 3） |
| `retry_config.retry_after` | 重试间隔秒（默认 5） |
| `timeout` | 请求超时秒（默认 60） |

### 1.2 模型池（models.model_pool）

**文本模型（text_models）** — 每项配置：

| 字段 | 说明 |
|------|------|
| `name` | 模型别名，用于 `agent_modes` 引用 |
| `model` | LiteLLM 模型标识符（如 `openai/doubao-seed-1-8-251228`） |
| `api_key` | API 密钥，格式 `$ENV_VAR_NAME` |
| `api_base` | API 端点 URL |
| `capabilities` | `[text]` 或 `[text, image]` |
| `weight` | 负载均衡权重（默认 1.0） |
| `priority` | 优先级，数字越小越优先 |
| `temperature` | 生成温度 0-2，0 为确定性输出 |
| `max_tokens` | 单次响应最大**输出** token 数（与上下文窗口是不同概念） |
| `context_window` | 输入**上下文窗口**上限（可选）；用于触发上下文压缩与用量警告。留空则自动探测（litellm）→ 内置默认表 → 128k 兜底 |

**多模态模型（multimodal_models）** — 同 text_models，额外要求 `capabilities` 含 `image`

### 1.3 智能体模式（models.agent_modes）

| 配置项 | 说明 |
|--------|------|
| `coding.primary_model` | 主模型（模型池中的 `name`） |
| `coding.fallback_models` | 备用模型列表（如 `[doubao-seed, kimi-k2.5]`） |
| `coding.multimodal_fallback` | 多模态备用模型（处理图片时使用） |
| `coding.temperature` | 温度参数，覆盖模型池默认值 |
| `debugger.*` | 同上，用于 Debug 模式 |
| `tester.*` | 同上，用于 Test 模式 |
| `manager.*` | 同上，用于 Supervisor/Manager 模式 |

### 1.4 传统模式（models.chat_model / models.vlm_model）

当 `gateway.enabled = false` 时使用。字段：`type`, `model`, `api_base`, `api_key`, `temperature`, `top_p`, `max_tokens`, `context_window`, `timeout`, `max_retries`

### 1.5 上下文窗口解析（context_window）

每个模型的输入上下文窗口由 `ContextWindowResolver` 统一解析，按以下优先级取值，可按模型自定义（如 200k / 400k / 1M）：

| 优先级 | 来源 | 说明 |
|--------|------|------|
| 1 | config `context_window` | 模型条目显式配置（`model_pool` / `chat_model` / `vlm_model` / `profiles` 均可） |
| 2 | litellm 自动探测 | `litellm.get_model_info().max_input_tokens` |
| 3 | 内置默认表 | litellm 无数据时兜底（如 kimi 系列） |
| 4 | 全局兜底 | 128k |

> `context_window`（输入窗口，触发压缩/警告）与 `max_tokens`（单次响应输出上限）是两个独立概念，请勿混淆。

---

## 2. Agent 行为治理（agent）

| 配置项 | 说明 / 可选值 |
|--------|-------------|
| `permission_mode` | `auto_approve_safe` \| `ask_sensitive` \| `deny_dangerous`（默认 ask_sensitive） |
| `reflection_enabled` | `true` / `false` — Reflexion 反思写入长期记忆（消融开关） |
| `intent_router.enabled` | `true` / `false` — 启用意图路由 |
| `intent_router.llm_fallback` | `true` / `false` — 关键词无法判定时 LLM 兜底 |
| `subagents.isolate_context` | `true` / `false` — 子 Agent 独立上下文 |

---

## 3. 记忆系统（memory）

| 配置项 | 说明 / 默认值 |
|--------|-------------|
| `enabled` | `true` / `false` |
| `user_id` | 用户 ID（记忆隔离） |
| `search_limit` | 检索最大记忆数（默认 5） |
| `retrieval.hybrid` | `true` / `false` — BM25+向量 RRF 融合 |
| `retrieval.rrf_k` | RRF 融合常数（默认 60） |
| `retrieval.rerank` | `true` / `false` — 二阶段重排 |
| `retrieval.query_transform` | `true` / `false` — 查询改写/HyDE（默认关） |
| `retrieval.top_k` | 注入上下文候选数（默认 5） |
| `tiered.enabled` | `true` / `false` — 分层记忆管理器 |
| `tiered.short_term_capacity` | 短期记忆最大消息数（默认 100） |
| `tiered.working_memory_capacity` | 工作记忆最大上下文数（默认 10） |
| `tiered.working_memory_ttl_hours` | 工作记忆过期小时（默认 24） |
| `tiered.decay_half_life_days` | 衰减半衰期天（默认 30） |
| `tiered.min_decay_factor` | 最小衰减因子（默认 0.1） |

---

## 4. 工具系统（tools）

| 配置项 | 说明 |
|--------|------|
| `enabled` | 启用的工具列表，如 `[edit, read, write, grep, ls, tree, bash, web_crawl, web_search]` |
| `configs.web_crawl.api_key` | Firecrawl API 密钥 `$FIRECRAWL_API_KEY` |
| `configs.web_search.api_key` | Tavily 搜索密钥 `$TAVILY_API_KEY` |
| `mcp_servers.<name>.transport` | MCP 传输协议：`streamable_http` / `stdio` |
| `mcp_servers.<name>.url` | MCP 服务端点 URL |

---

## 5. 沙箱（sandbox）

| 配置项 | 说明 / 默认值 |
|--------|-------------|
| `enabled` | `true` / `false`（默认 false） |
| `provider` | `docker` |
| `image` | Docker 镜像（默认 `python:3.12-slim`） |
| `working_dir` | 容器工作目录（默认 `/workspace`） |
| `resource_limits.cpu` | CPU 限制（默认 1.0） |
| `resource_limits.memory` | 内存限制（默认 512M） |
| `resource_limits.disk` | 磁盘限制（默认 1G） |
| `resource_limits.pids_limit` | 最大进程数（默认 100） |
| `network` | `disabled` \| `bridge` \| `host` |
| `timeout` | 执行超时秒（默认 60） |

---

## 6. 会话与工作流（session / workflow）

| 配置项 | 说明 / 默认值 |
|--------|-------------|
| `session.auto_resume` | `true` / `false` — 启动自动恢复上次会话 |
| `workflow.enabled` | `true` / `false` — 启用多 Agent 模式 |
| `workflow.default_mode` | `single` \| `workflow` \| `subagents` |
| `workflow.max_fix_iterations` | Plan-Code-Test-Fix 最大修复轮数（默认 3） |
| `workflow.max_concurrent_subagents` | 子 Agent 并发上限（默认 1） |
| `workflow.timeout_seconds` | 工作流超时秒（默认 300） |

---

## 7. 环境变量（.env）

| 变量名 | 用途 |
|--------|------|
| `DEEPSEEK_API_KEY` | DeepSeek API 密钥 |
| `ARK_API_KEY` | 火山引擎 ARK API 密钥（豆包模型） |
| `KIMI_API_KEY` | Kimi API 密钥 |
| `DASHSCOPE_API_KEY` | 阿里云 DashScope API 密钥（Qwen） |
| `FIRECRAWL_API_KEY` | Firecrawl 网页爬取密钥 |
| `TAVILY_API_KEY` | Tavily 搜索密钥 |
| `LANGSMITH_API_KEY` / `LANGSMITH_TRACING` / `LANGSMITH_PROJECT` | LangSmith 追踪配置 |
| `OPENAI_API_KEY` / `MEM0_API_KEY` | Mem0 记忆服务密钥 |
| `MINI_OPENCODE_CONFIG` | 自定义 config.yaml 路径 |
| `PROJECT_ROOT` | Agent 操作的目标项目根目录 |
| `PYTHONIOENCODING` | 建议设 `utf-8`（Windows 避免 UnicodeEncodeError） |

---

## 8. 一行开关跑消融

四支柱消融实验可通过以下 config.yaml 开关控制：

| 支柱 | 开关 | 默认 |
|------|------|------|
| 意图安全 | `agent.permission_mode` | `ask_sensitive` |
| 意图路由 | `agent.intent_router.enabled` / `.llm_fallback` | `true` / `false` |
| 执行规划 | `agent.reflection_enabled` | `true` |
| 上下文隔离 | `agent.subagents.isolate_context` | `true` |
| 检索 | `memory.retrieval.{hybrid,rerank,query_transform,top_k}` | hybrid+rerank on |
| 子Agent并发 | `workflow.max_concurrent_subagents` | `1` |

### 复现命令

```powershell
.venv\Scripts\activate.ps1
python -m evaluation.scripts.eval_intent      # 意图安全
python -m evaluation.scripts.eval_retrieval   # 检索
python -m evaluation.scripts.eval_context     # 上下文管理
python -m evaluation.scripts.eval_planning    # 执行规划
```
