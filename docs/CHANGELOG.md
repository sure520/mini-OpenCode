---
title: mini-OpenCode 开发日志 / 迭代记录
created: 2026-07-20
updated: 2026-07-23
status: 持续更新
---

# mini-OpenCode 开发日志 / 迭代记录

---

## 2026-07-22: 按模型可自定义上下文窗口 + 输出上限修正

### 新增能力

- **按模型上下文窗口**: 新增 `ContextWindowResolver`（`services/context_window/window_resolver.py`）作为单一来源统一解析每个模型的输入窗口，优先级：config `context_window` → `litellm.get_model_info` 自动探测 → 内置默认表 → 128k 兜底
- **config 新增 `context_window` 字段**: 可为 `model_pool` / `chat_model` / `vlm_model` / `profiles` 每个模型自定义输入窗口（如 200k / 400k / 1M）
- **TUI 支持**: `AddModelScreen` 新增 “Context Window” 输入框；`config_writer` 持久化该字段

### 修复 Bug

- **上下文窗口逻辑分散且失效**: `token_tracker` 用量警告依赖硬编码窗口、`coding_agent` 压缩器读取失效的 `model.context_length`（永远回落 128k），二者不一致且无法通过 config 覆盖 → 统一改为 `ContextWindowResolver`
- **`max_tokens` 误设为 200000**: `chat_model` / `vlm_model` / `profiles` 的输出上限被误当成上下文窗口填成 200000（超出模型实际输出限制）→ 修正为 8192；输入窗口改由独立的 `context_window` 承载

### 概念澄清

- `context_window`（输入上下文窗口，触发压缩/警告）与 `max_tokens`（单次响应输出上限）是两个独立概念

---

## 2026-07-17: 生产级 Agent Harness 重构 — 四支柱 + 评测闭环

### 新增能力

- **意图安全**: 工具意图三级权限（safe/sensitive/dangerous）+ `ToolIntentClassifier` + `ToolGuardMiddleware` + HITL 确认
- **上下文管理**: 五阶段压缩管道（去重→截断→归档→摘要→注入）+ Token 预算 + 防抖/冷却状态机 + 子 Agent 上下文隔离
- **智能检索**: BM25 + 稠密向量 RRF 融合 + Rerank + 可选 HyDE 查询改写
- **执行规划**: `PlanManager`（结构化 Plan/Step、依赖阻塞、JSON 持久化）+ Reflexion 反思闭环
- **评测体系**: 自建 evaluation harness（SWE-bench / PRDBench / OctoCodingBench 适配器 + 多 Judge + 报告生成）
- **消融脚本**: `eval_intent` / `eval_retrieval` / `eval_context` / `eval_planning`（四支柱各自独立运行）

### 量化指标

| 支柱 | 指标 | 结果 |
|------|------|------|
| 意图安全 | 危险操作召回率 | **100%** |
| 意图安全 | 安全工具误拦率（FPR） | **0%** |
| 意图安全 | 请求路由准确率 | **100%** |
| 上下文管理 | 压缩节省率 | **92.9%** |
| 上下文管理 | 窗口溢出预防率 | **100%** |
| 上下文管理 | 长任务 Token 成本降幅 | **92.9%** |
| 智能检索 | Recall@5 提升 | BM25-only 0.594 → hybrid+rerank **1.000**（**+68.4%**） |

### 架构调整

- `AgentProfile`（静态模板）与 `AgentSession`（运行时）解耦，支持热切换
- `ContextPipeline` 替代原 `ContextCompressor` 单点，五阶段管道化
- `MemoryManager`（新编排器）替代直接 `MemoryService` 调用，支持多 Provider

---

## 2026-05-10: 流式 Markdown 渲染稳定性与智能自动滚动增强

### 修复 Bug

- **Markdown 流式渲染闪烁**: `md.update()` 高频全量替换导致标题文字一闪一闪
- **流式输出期间无自动滚动**: 用户必须手动滚动才能看到最新内容
- **实现自动滚动后滚动完全失效**: `watch_scroll_y` 覆盖导致滚动条位置不正确、滚轮失效

### 解决方案

- 双路径异步渲染：流式增量阶段简化渲染，完成后再完整 Markdown 渲染
- 智能自动滚动：`_auto_scroll_during_stream` 标志 + 用户上滚检测 + 回到底部恢复
- 关键修复：`watch_scroll_y` 中先调用 `super()`，用 `_programmatic_scroll` 防止反馈循环
- 方法签名匹配：`watch_scroll_y(self, old_value, new_value)` 而非 `(self, new_value)`

---

## 2026 上半年: 基础架构搭建

### 新增能力

- LangGraph 核心 Agent 框架：`create_coding_agent` + `CodingAgentState` + `MessagesState`
- Textual TUI：`ConsoleApp` + `MainScreen` + Toad 组件家族（Conversation / Block / Prompt / Sidebar / Throbber）
- 工具系统：14 个内置工具（file / fs / terminal / web / todo / question / date）+ MCP 外部工具
- 模型网关：LiteLLM Router 能力感知路由 + 负载均衡 + 故障转移
- 记忆系统：`TieredMemoryManager` 三层架构 + Mem0 集成 + `ContextCompressor`
- 多 Agent 系统：Supervisor-Worker（PLANNER / EXPLORE / CODER / TESTER / DEBUGGER）+ Workflow DAG
- 沙箱：Docker 容器隔离 + 资源限制 + 网络安全
- 14 个 Slash 命令：`/clear` `/new` `/resume` `/exit` `/export` `/logs` `/mcp-reload` `/mcp-status` `/skills` `/workflow` `/memory` `/model` `/sandbox` `/quit`

### 修复 Bug

- LangGraph 会话中断导致 LLM API 400：`_sanitize_checkpoint()` 清理孤儿 `tool_calls`
- Windows PowerShell 终端兼容：`CrossPlatformTerminal` + `PYTHONIOENCODING=utf-8`
- LangGraph SqliteSaver 持久化：需单独安装 `langgraph-checkpoint-sqlite`
- HITL `question_handler` 重复触发 interrupt：`question_tool` 上移至 Supervisor 层
- 前端 `todo_write` 工具字段名不匹配：`title` vs `content` 统一为 `content`

### 性能优化

- 上下文压缩：50% 阈值触发 + 状态机冷却保护 + 预压缩归档
- 模型请求：主备模型故障转移 + 重试机制 + 超时控制
- TUI 渲染：流式 token 输出 + `MarkdownStream` + `call_after_refresh` 合并刷新周期

### 架构调整

- 从单 Agent 演进为多 Agent（Subagents）+ Workflow DAG 三模式
- 记忆从单层 Mem0 演进为三层（短期/工作/长期）+ 文件持久化
- 评测系统从内嵌模块解耦为独立 `evaluation/` 目录
- 中间件从内联代码重构为插件式 Middleware Pipeline

---

## 2025 下半年: 项目初始化

### 新增能力

- 项目骨架：`uv` + `pyproject.toml` + LangGraph + Textual
- 基础 Agent 循环：ReAct 模式（思考 → 工具调用 → 观察 → 再思考）
- 基础工具：edit / read / write / grep / ls / bash
- TUI 框架：Textual App + MainScreen + 基础聊天渲染
- 配置系统：`config.yaml` + `$ENV_VAR` 展开 + 线程安全缓存
- LangSmith 集成：轨迹追踪 + 评测实验
