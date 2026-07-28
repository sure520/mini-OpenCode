---
title: mini-OpenCode 功能说明文档
created: 2026-07-23
updated: 2026-07-23
status: 稳定
---

# mini-OpenCode 功能说明文档

## 一、工具列表（14 个内置工具）

### 1. edit — 精准文件编辑

- **功能用途**: 替换文件中唯一的文本块。`old_str` 必须在文件中唯一，否则拒绝执行。
- **触发条件**: Agent 需要修改文件内容时自主调用
- **输入参数**: `path`（绝对路径）、`old_str`（原文本，需唯一）、`new_str`（新文本）
- **输出结果**: 成功时返回确认消息，失败时返回错误原因
- **边界情况**: `old_str` 与 `new_str` 相同时报错；不支持相对路径

### 2. read — 文件读取

- **功能用途**: 读取文件内容并返回带行号的结果
- **输入参数**: `path`（绝对路径）、`read_range`（可选，`[start, end]`，1-indexed，-1 表示到尾）
- **输出结果**: Markdown 代码块格式的文件内容
- **边界情况**: 大文件自动截断；仅支持绝对路径

### 3. write — 文件创建/覆写

- **功能用途**: 创建新文件或覆写已有文件
- **输入参数**: `path`（绝对路径）、`content`（文本内容，可为空字符串）
- **输出结果**: 成功/失败消息
- **边界情况**: 路径为目录时返回错误

### 4. grep — 代码搜索（ripgrep）

- **功能用途**: 基于 ripgrep 的正则文件内容搜索
- **输入参数**: `pattern`（正则）、`path`、`glob`（文件过滤）、`output_mode`（content/files_with_matches/count）、`A/B/C`（上下文行）、`n`（行号）、`i`（大小写不敏感）、`type`（文件类型）、`multiline`（多行模式）、`head_limit`、`offset`
- **输出结果**: 匹配结果（受 head_limit/offset 限制）
- **边界情况**: 默认忽略 node_modules/.git/__pycache__ 等目录；始终使用此工具而不应通过 bash 执行 grep/rg

### 5. ls — 目录列表

- **功能用途**: 列出目录内容，目录优先排序
- **输入参数**: `path`（绝对路径）、`match`（glob 白名单）、`ignore`（glob 黑名单）
- **输出结果**: 格式化的文件/目录名列表
- **边界情况**: 默认忽略 node_modules/.git/__pycache__/.venv 等

### 6. tree — 树状目录

- **功能用途**: 以树状结构递归展示目录
- **输入参数**: `path`（绝对路径）
- **输出结果**: 树状字符图

### 7. code_search — 语义代码搜索

- **功能用途**: BM25 + 稠密向量 RRF 融合 + Rerank 的语义搜索
- **触发条件**: 需要理解代码意图而不仅仅是关键字匹配时调用
- **特殊逻辑**: 可选 HyDE 查询改写；融合 Recall@5 相比纯 BM25 提升 68.4%

### 8. bash — Shell 命令执行

- **功能用途**: 在终端中执行命令（可选 Docker 沙箱隔离）
- **输入参数**: `command`（命令）、`reset_cwd`（回到项目根目录）、`timeout`（超时秒数）、`use_sandbox`（是否沙箱）
- **输出结果**: 命令输出（含 exit code）
- **安全策略**:
  - 命令白名单（`is_allowed_command` 按 `;`/`|`/`&&` 拆分校验每个子命令首词）
  - 危险模式正则拦截（`is_dangerous_command`：`rm -rf /`、`mkfs`、`dd if=`、`format`、`shutdown` 等）
  - Windows PowerShell 平台感知 hint（`;` 而非 `&&`）
  - Docker 沙箱模式：CPU/内存/磁盘/PID 限制 + 网络隔离

### 9. web_search — 网络搜索（Tavily）

- **功能用途**: 使用 Tavily 搜索引擎搜索网络
- **依赖**: `TAVILY_API_KEY`

### 10. web_crawl — 网页爬取（Firecrawl）

- **功能用途**: 爬取网页内容
- **依赖**: `FIRECRAWL_API_KEY`

### 11. todo_write — 任务列表管理

- **功能用途**: 结构化任务列表（create/update/delete）
- **触发条件**: Agent 规划多步骤任务时创建 TODO 列表
- **重要**: 字段名统一为 `content`（非 `title`），前后端需一致

### 12. get_today_date — 当前日期

- **功能用途**: 返回当前日期，供 Agent 感知时间上下文

### 13. question — HITL 人机协同

- **功能用途**: Agent 遇到不确定操作时向用户提问，等待回复后继续
- **触发条件**: 权限守卫模式为 `ask_sensitive` 且操作被判定为 sensitive 级；或显式需要用户决策
- **重要约束**: 仅 Supervisor 层可调用，子 Agent 不能直接调用

### 14. plan_review — 规划审查

- **功能用途**: 对 `TaskPlan` 做结构化和完整性校验

---

## 二、Agent 决策逻辑说明

### 2.1 整体决策循环（ReAct 模式）

```
用户输入 → LLM 推理 → 决策：回复 or 调用工具？
                         ↓
                  工具执行 → ToolMessage 返回 → LLM 继续推理
                         ↓
                  不再调用工具 → 输出最终回复
                         ↓
              MemoryMiddleware 记忆同步
                         ↓
          ReflectionMiddleware 反思写入长期记忆
```

### 2.2 意图路由（Intent Router）

当 `agent.intent_router.enabled = true` 时：
- **关键词规则优先**: `debug/fix/error/bug` → debugger；`test/assert` → tester；默认 → coding
- **LLM 兜底**（可选）: 关键词无法判定时调用 LLM 分类
- **路由结果**: 切换到对应的 `AgentProfile`（不同的 System Prompt + 工具集 + 模型）

### 2.3 工具意图分级

`ToolIntentClassifier` 对每个工具调用做三级分类：

| 级别 | 包含工具 | 处理方式 |
|------|---------|---------|
| **Safe** | read, grep, ls, tree, code_search, get_today_date | 自动放行 |
| **Sensitive** | edit, write, web_search, web_crawl, todo_write, bash（受限） | 可选 HITL 确认 |
| **Dangerous** | bash 危险命令（rm -rf /, mkfs, dd if=, format, shutdown） | 硬拦截 |

CRITICAL 级别永远硬拦不询问。

### 2.4 权限守卫模式

| 模式 | Safe | Sensitive | Dangerous |
|------|------|-----------|-----------|
| `auto_approve_safe` | 自动放行 | 记录日志放行 | 拒绝 |
| `ask_sensitive`（默认）| 自动放行 | HITL 询问 | 拒绝 |
| `deny_dangerous` | 自动放行 | 记录日志放行 | 拒绝 |

### 2.5 上下文压缩决策

- 触发条件：Token 使用量超过 50% 上下文窗口
- 上下文窗口来源：`ContextWindowResolver` 按 config `context_window` → litellm 自动探测 → 内置默认表 → 128k 兜底逐级解析，可按模型自定义（如 200k/400k/1M）
- 五阶段管道：去重 → 截断 → 归档 → 摘要 → 注入
- 状态机保护：连续两次压缩节省率 < 5% 跳过；失败后 600s 冷却
- 预压缩归档：结果缓存到 `HistoryManager`

### 2.6 模型选择与故障转移

- **能力路由**: 文本请求 → text_models；含图片 → multimodal_models
- **负载均衡**: 按 `weight` 权重轮询
- **故障转移**: 主模型失败 → fallback_models 列表逐个尝试
- **重试**: 最多 `max_retries` 次，间隔 `retry_after` 秒

### 2.7 Checkpoint 清理

`AgentController._sanitize_checkpoint()` 每轮执行前：
1. 扫描 LangGraph checkpoint 中的 `AIMessage`
2. 检查每个 `tool_calls` 是否有对应 `ToolMessage` 响应
3. 清理孤儿 `tool_calls`（上一轮被取消的残留）
4. `MessageValidationMiddleware` 补全不完整的 `tool_call` JSON

---

## 三、各功能模块详解

### 3.1 文件操作（edit / read / write）

| 工具 | 关键逻辑 |
|------|---------|
| edit | 精准文本替换；old_str 必须唯一；仅绝对路径 |
| read | 带行号逐行显示；支持 read_range 范围；大文件自动截断 |
| write | 创建/覆写；路径为目录时错误；content 可为空 |

### 3.2 文件系统操作

| 工具 | 关键逻辑 |
|------|---------|
| grep | ripgrep 包装；三种 output_mode；A/B/C 上下文行；multiline 跨行模式 |
| ls | glob 过滤；默认忽略 node_modules/.git/__pycache__ 等 |
| tree | 递归树状展示 |
| code_search | BM25 + 向量 RRF 融合 + Rerank；可选 HyDE 改写 |

### 3.3 终端命令（bash）

**双模式**:
- **沙箱模式**（`sandbox.enabled=true`）: Docker 容器执行 → 资源隔离 → 网络安全
- **直接模式**（默认）: 命令白名单 + 危险模式正则 + 平台感知

**跨平台**:
- Windows: PowerShell cmdlets（Get-ChildItem/Select-String/Get-Process 等）
- Unix: 标准命令（ls/cd/git/python/npm/curl 等）

### 3.4 Web 能力

- `web_search`（Tavily）: 网络搜索，结构化结果
- `web_crawl`（Firecrawl）: 网页爬取，深度控制

### 3.5 任务管理（todo_write）

结构化任务列表，前后端双向同步。支持 create/update/delete 操作。

### 3.6 人机协同（question）

HITL 中断机制：Agent 提问 → TUI 渲染 QuestionCard → 用户回复 → Agent 继续。
仅 Supervisor 层可调用。

### 3.7 MCP 工具（外部工具集成）

通过 MCP 协议动态加载外部工具（如 `docs-langchain`）：
- **SecurityGovernor**: 四级权限（READ/WRITE/EXECUTE/ADMIN）+ 四级风险（LOW/MEDIUM/HIGH/CRITICAL）
- **AuditLogger**: JSON 审计日志 → `.logs/mcp_audit/`
- **速率限制**: `max_calls_per_minute` 防滥用

### 3.8 规划系统（Planning）

- 结构化 Plan：Step 列表，每 Step 有 `id/description/dependencies/status`
- 依赖阻塞：前置 Step 完成前后续不能开始
- JSON 持久化：支持中断恢复
- `plan_review_tool`：结构和完整性校验

### 3.9 反思系统（Reflection）

任务完成后的自我评估：分析成功/失败模式 → 沉淀经验到长期记忆。
`reflection_enabled` 开关支持消融实验。
