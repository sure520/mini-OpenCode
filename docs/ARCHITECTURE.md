---
title: mini-OpenCode 项目架构文档
created: 2026-07-23
updated: 2026-07-23
status: 稳定
---

# mini-OpenCode 项目架构文档

## 一、整体流程链路

mini-OpenCode 是一个基于 **LangGraph** 的 AI Coding Agent。用户通过 **Textual TUI** 输入请求后，整体执行链路如下：

1. **用户输入**: `ToadPrompt`（Textual 终端输入框）接收用户消息或 `/` 命令
2. **路由与控制**: `AgentController.handle_user_input()` 接收输入，`_sanitize_checkpoint()` 清理上次中断的孤儿 `tool_calls`
3. **智能体推理**: 调用 LangGraph Agent Graph (`create_coding_agent`) 进行迭代推理
4. **中间件管道**: MemoryMiddleware（记忆预取/注入）→ SummarizationMiddleware（摘要）→ ToolGuardMiddleware（权限）→ ReflectionMiddleware（反思）
5. **LLM 调用**: 通过 `ModelGateway`（LiteLLM Router）进行能力感知路由和负载均衡
6. **工具执行**: Agent 决策调用工具 → 工具执行 → 结果返回 Agent → 继续推理
7. **流式渲染**: `AIMessageChunk` 通过 `MarkdownStream` 逐 token 渲染到 `ToadConversation`
8. **记忆同步**: 每轮对话结束后，`MemoryMiddleware` 将交互写入分层记忆系统

### 两种运行模式

- **单 Agent 模式**（默认）: `coding_agent` 直接处理所有请求
- **Subagents 模式**: Supervisor 调度 5 个专项子 Agent（PLANNER / EXPLORE / CODER / TESTER / DEBUGGER），内部以 Plan-Code-Test-Fix 条件跳转编排（最多 3 次迭代）

> 注：早期的独立「Workflow DAG 模式」已废弃并移除，其 Plan-Code-Test-Fix 编排能力已并入 Subagents 模式。

---

## 二、模块职责

### `src/mini_opencode/agents/` — 智能体层

| 模块 | 职责 |
|------|------|
| `coding_agent.py` | 核心 Agent 构建工厂，组合 Model + Tools + Middleware + Prompt 编译为 LangGraph agent |
| `profile.py` | `AgentProfile` 静态定义（角色/工具集/权限/上下文策略），与运行时 `AgentSession` 解耦 |
| `session.py` | `AgentSession` 运行时容器（记忆管理器/治理器/追踪器） |
| `state.py` | `CodingAgentState`（继承 `MessagesState` + `todos` + `memory_context`） |
| `intent/` | 意图识别：`tool_intent.py`（工具安全分级）+ `request_router.py`（请求关键词路由） |
| `planning/` | 规划系统：`plan.py`（结构化 Plan/Step/依赖）+ `plan_manager.py`（持久化）+ `reflection.py`（反思循环） |
| `middleware/` | 插件式中间件：MemoryMiddleware / ToolGuard / ToolErrorEnhancer / MessageValidation / Reflection |
| `subagents/` | 多 Agent Supervisor-Worker：registry（子Agent定义）+ builder（图构建）+ supervisor（编排+HITL）+ runner（执行） |

### `src/mini_opencode/tools/` — 工具系统（14 个内置工具）

| 目录 | 包含工具 |
|------|---------|
| `file/` | `edit_tool`（精准文本替换）、`read_tool`（行号读取）、`write_tool`（创建/覆写） |
| `fs/` | `grep_tool`（ripgrep）、`ls_tool`（文件列表）、`tree_tool`、`code_search_tool`（语义搜索） |
| `terminal/` | `bash_tool`（跨平台shell：Docker沙箱/直接执行，含命令白名单+危险模式拦截） |
| `web/` | `web_search_tool`（Tavily）、`web_crawl_tool`（Firecrawl） |
| `todo/` | `todo_write_tool`（任务列表管理） |
| `mcp/` | MCP 工具管理 + `SecurityGovernor`（权限/限流/审计） |
| `sandbox/` | Docker 沙箱（资源限制/网络隔离/命令执行） |
| `question/` | `question_tool`（HITL 人机协同中断，仅 Supervisor 层可用） |
| `date/` | `get_today_date_tool`（当前日期） |

### `src/mini_opencode/cli/` — TUI 界面层（Textual）

| 模块 | 职责 |
|------|------|
| `app.py` | `ConsoleApp` 应用壳（信号处理 SIGINT/SIGTERM + 优雅关闭） |
| `screens/main_screen.py` | `MainScreen` 主布局（sidebar + conversation blocks） |
| `components/toad/` | Toad 组件家族：Conversation / Block / Prompt / Sidebar / Throbber / PlanView |
| `components/terminal/` | `TerminalView`（终端输出 + 鼠标选择 + ResizeGrip 调整大小） |
| `components/editor/` | `EditorTabs` 标签页代码查看器 |
| `components/todo/` | `TodoListView` 任务管理 |
| `components/workflow/` | `WorkflowView` 子Agent 工作流进度 |
| `controllers/agent_controller.py` | **核心编排器**（~1097行）：所有Agent模式/工具调用/记忆/会话/取消/模型切换 |
| `controllers/command_controller.py` | 14 个 Slash 命令 |
| `controllers/streaming_handler.py` | Token 流式输出到 ToadConversation（MarkdownStream） |

### `src/mini_opencode/services/` — 服务层

| 模块 | 职责 |
|------|------|
| `model_gateway.py` | LiteLLM Router 能力感知路由（文本/多模态分流）+ 负载均衡 + 故障转移 |
| `memory_service.py` | Mem0 长期记忆包装（add/search/delete/get_all） |
| `memory/manager.py` | `MemoryManager` 新一代编排器（MemoryStore 文件持久化 + 多 Provider） |
| `memory/tiered_memory.py` | `TieredMemoryManager` 三层记忆（短期/工作/长期） |
| `memory/compressor.py` | `ContextCompressor` 多阶段智能压缩管道 |
| `context_window/` | `TokenCounter` + `ContextBudgetManager` + `SlidingWindowManager` |
| `context_pipeline/` | 五阶段压缩管道（去重→截断→归档→摘要→注入） |
| `retrieval/` | 混合检索：BM25 + 稠密向量 RRF 融合 + Rerank + HyDE 查询改写 |
| `session_manager.py` | SQLite checkpointer 生命周期管理（SqliteSaver） |
| `token_tracker.py` | 会话级 Token+费用追踪（按模型定价） |
| `error_analyzer/` | `ErrorClassifier` + `SelfHealingRetryLoop` |
| `multimodal/` | 图片加载/缩放/base64编码 + VLM 内容块构建 |
| `shell/` | 跨平台 Shell 抽象（POSIX + Windows）+ SharedShell 单例 |

### `src/mini_opencode/config/` — 配置层

| 模块 | 职责 |
|------|------|
| `config.py` | YAML 配置加载器 + `$ENV_VAR` 展开 + 线程安全缓存 + `reset_config_cache()` |
| `config_writer.py` | 安全 YAML 写入（模型配置持久化 / Agent 模式切换） |

### `evaluation/` — 评测体系（独立模块）

数据集适配（SWE-bench / PRDBench / OctoCodingBench）+ 多 Judge（Rule / LLM / Hybrid）+ AgentBridge + 报告生成 + LangSmith 集成

---

## 三、核心设计思想

### 1. 为什么用 Prompt 调度而非硬编码规则

- **灵活性**: Prompt 模板（Jinja2）可动态注入项目根目录、平台信息、已加载 Skills、记忆上下文
- **多角色复用**: 同一 Agent 框架通过不同 System Prompt 切换 coding / debugger / tester / manager 四种模式
- **可观测性**: Prompt 变更只需修改 `.md` 模板，无需重新编译代码
- **模板与运行时分离**: `AgentProfile`（静态定义）与 `AgentSession`（运行时状态）解耦，支持热切换

### 2. 为什么工具独立

- **安全隔离**: 每个工具独立实现，`bash_tool` 内置命令白名单 + 危险模式正则拦截（`rm -rf /`、`mkfs`、`dd if=`）
- **可控组合**: `AgentProfile.tool_names` 声明允许的工具集，不同模式拥有不同工具权限
- **热插拔**: MCP 工具动态加载，`config.yaml` 一行开关控制工具启用/禁用
- **意图分级**: `ToolIntentClassifier` 对每个工具调用做三级分类（safe / sensitive / dangerous），`ToolGuardMiddleware` 按 mode 执行

### 3. Agent = 静态模板 + 运行时

`AgentProfile` 是静态定义（角色、工具集、模型模式、Prompt 模板、权限和上下文策略），`AgentSession` 是运行时容器（记忆管理器、治理器、追踪器）。同一 Profile 可派生多个隔离会话，支持角色复用和热切换。

### 4. 记忆分层架构

短期记忆（MessagesState 承载）→ 工作记忆（24h TTL，容量 10）→ 长期记忆（Mem0 向量检索 + 衰减+重要性评分）。`ContextCompressor` 五阶段管道（去重→截断→归档→摘要→注入）在 Token 超过 50% 上下文窗口时触发。

### 5. 多 Agent 边界策略

- **不无脑上多 Agent**: 通信开销 / 调试复杂度 / Token 消耗可控
- **子 Agent 工具白名单**: 每个子 Agent 只能使用注册给自己的工具
- **深度上限**: `max_subagent_depth=1` 限制嵌套
- **并发上限**: `max_concurrent_subagents=1` 对齐 Claude Code 单并发
- **上下文隔离**: `isolate_context=true` 时子 Agent 拥有独立上下文

---

## 四、关键技术难点 & 解决方案

### 难点 1: LangGraph 会话中断导致 LLM API 400 错误

**问题**: 用户取消 Agent 执行后，checkpoint 中残留孤儿 `tool_calls`（有 `tool_call` 无 `ToolMessage`），下次推理时 LLM 拒绝处理未闭合的 `tool_calls` 序列。

**解决**: `AgentController._sanitize_checkpoint()` 在每轮用户输入前自动扫描 checkpoint，清理孤儿 `tool_calls`。`MessageValidationMiddleware` 提供额外的 checkpoint 级修复。

### 难点 2: Textual Markdown 流式渲染闪烁

**问题**: AI 回复流式输出时 Markdown 标题文字一闪一闪。根因是 `md.update()` 高频全量替换导致 Markdown 完整重新解析，中间态被短暂渲染后替换。

**解决**: 双路径异步优化——流式增量阶段使用简化渲染（跳过复杂 Markdown 解析），完成后再做完整 Markdown 渲染。

### 难点 3: 覆盖 Textual `watch_scroll_y` 导致滚动完全失效

**问题**: 添加自定义 `watch_scroll_y` 后，滚动条位置不正确、鼠标滚轮失效、无法拖动滚动条。根因是覆盖了 `Widget.watch_scroll_y()` 内部三个关键操作（`scrollbar.position` 更新、`_refresh_scroll`、`_check_anchor`）。

**解决**: `watch_scroll_y` 中首先调用 `super().watch_scroll_y(old_value, new_value)`，使用 `_programmatic_scroll` 守卫防止反馈循环。

### 难点 4: Checkpoint 中 incomplete `tool_calls` 序列

**问题**: 流式模式下异常中断可能产生不完整的 `tool_calls` JSON（缺参数或缺闭合括号），LLM 无法解析返回 400。

**解决**: `MessageValidationMiddleware` 在进入 Agent 前修复不完整的 `tool_call` 序列，必要时补全或剔除。`StreamingContextScrubber` 过滤记忆上下文标签。

### 难点 5: Windows PowerShell 终端兼容性

**问题**: `bash_tool` 在 Windows 上需要处理 PowerShell 语法差异（如用 `;` 而非 `&&` 链接命令）、编码问题（`UnicodeEncodeError`）、`subprocess` 默认编码。

**解决**: `CrossPlatformTerminal` 抽象层 + 平台感知 hint 反馈给 LLM 自行修正 + `PYTHONIOENCODING=utf-8` 环境变量 + `subprocess.run(text=True)` 显式指定 UTF-8。

### 难点 6: 上下文压缩的稳定性和效率

**问题**: 长对话中 Token 超限时如何在不丢失关键信息的前提下压缩——压缩太激进丢失上下文、太保守 Token 浪费。且压缩可能"抖动"（连续触发低效压缩烧 Token）。

**解决**: 五阶段管道（去重→截断→归档→摘要→注入）+ 状态机保护（连续两次低效压缩跳过、失败 600s 冷却）+ 预压缩归档（压缩结果缓存避免重复计算）。

### 难点 7: 多 Agent HITL 中断重复触发

**问题**: 子 Agent 调用 `question_tool` 时，`question_handler` 可能重复触发 `interrupt`，导致用户被同一问题反复询问。

**解决**: `question_tool` 上移至 Supervisor 层，子 Agent 不再直接调用。Supervisor 统一管理 HITL 中断，避免重复触发。
