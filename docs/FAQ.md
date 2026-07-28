---
title: mini-OpenCode 常见问题 FAQ
created: 2026-07-23
updated: 2026-07-23
status: 持续更新
---

# mini-OpenCode 常见问题 FAQ

本文档整理了开发过程中遇到的所有实际问题及其解决方案。

---

## 一、环境与启动问题

### Q: 启动时报 LangGraph 会话中断导致 LLM API 400 错误

**错误现象**: 取消 Agent 执行后，下一次对话 LLM 返回 400 Bad Request

**原因**: 用户取消 Agent 执行后，LangGraph checkpoint 中残留孤儿 `tool_calls`（有 `tool_call` 请求但无对应 `ToolMessage` 响应）。下次推理时 LLM（特别是 DeepSeek）拒绝处理未闭合的 `tool_calls` 序列

**解决方案**:
1. `AgentController._sanitize_checkpoint()` 在每轮用户输入前自动扫描 checkpoint，清理孤儿 `tool_calls`
2. `MessageValidationMiddleware` 提供额外的 checkpoint 级修复
3. 可手动删除 `.langgraph_api/` 下的 checkpoint 文件重置会话

---

### Q: Windows 上 Python 报 UnicodeEncodeError

**错误现象**: Python print/日志输出含中文时触发编码错误

**原因**: Windows 默认控制台编码不是 UTF-8

**解决方案**: 设置环境变量 `PYTHONIOENCODING=utf-8`。在 PowerShell 中：`$env:PYTHONIOENCODING='utf-8'`

---

### Q: Windows 上 subprocess.run(text=True) 输出乱码

**原因**: `subprocess.run` 在 Windows 上默认使用系统代码页而非 UTF-8

**解决方案**: 显式指定 `encoding='utf-8'` 和 `errors='replace'`

---

### Q: uv sync 或 pip install 在 PowerShell 中失败（执行策略限制）

**原因**: PowerShell 默认 Restricted 执行策略阻止运行脚本

**解决方案**: `Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope CurrentUser`

---

### Q: langgraph dev 不加载 .env 到进程环境变量

**原因**: `langgraph dev` 命令不会自动加载 `.env` 文件

**解决方案**: 启动前手动设置环境变量或通过 Makefile 启动（已包含环境变量设置）

---

### Q: make dev 报错 uvicorn WatchFilesReload 过滤失效导致 CPU 100%

**原因**: uvicorn 的 `WatchFilesReload` 在 langgraph dev 模式下硬编码了 `watch_filter`，ignore 配置被忽略，`.venv`/`node_modules` 等大目录被监听

**解决方案**: 在 `.langgraph_ignore` 文件中添加忽略模式

---

## 二、TUI / Textual 问题

### Q: Markdown 流式渲染时文字一闪一闪（闪烁）

**错误现象**: AI 回复流式输出时 Markdown 标题文字不稳定显示

**原因**: `md.update()` 在每次 token 到达时高频全量替换 Markdown，中间状态被短暂渲染后替换

**解决方案**: 双路径方案——流式增量阶段使用简化渲染（跳过完整 Markdown 解析），流式完成后再做完整 Markdown 渲染

---

### Q: 实现自动滚动后滚动条完全失效（无法拖动/滚轮无效）

**错误现象**: 滚动条位置不正确、鼠标滚轮失效、无法拖动滚动条

**原因**: `ConversationWindow.watch_scroll_y()` 覆盖了 Textual `Widget.watch_scroll_y()` 的内部实现。Textual 内部该方法执行三个关键操作：更新 `scrollbar.position`、调用 `_refresh_scroll()`、检查 `anchor`。覆盖后这些操作不再执行

**解决方案**:
1. 在 `watch_scroll_y` 中首先调用 `super().watch_scroll_y(old_value, new_value)`
2. 使用 `_programmatic_scroll` 守卫防止反馈循环
3. **关键规则**: 覆盖 Textual reactive watcher 必须调用 `super()`

---

### Q: Textual toggle_class API 变更后代码报错

**原因**: Textual 7.3.0+ 中 `toggle_class` 行为有变更，条件类应改用 `set_class` 方法

**解决方案**: `toggle_class` 用于开关；`set_class` 用于根据布尔值条件设置

---

### Q: DEFAULT_CSS 内联样式修改后不生效（无热加载）

**原因**: 修改组件内的 `DEFAULT_CSS` 字符串需要重启应用。只有 `CSS_PATH = 'app.tcss'` 外部文件支持热加载

**解决方案**: 开发期使用外部 `.tcss` 文件；`DEFAULT_CSS` 仅用于不需热加载的稳定样式

---

### Q: Textual TextArea Enter/Shift+Enter 交互异常

**原因**: Textual 对 TextArea 的按键绑定有特定规则，直接覆盖可能破坏默认行为

**解决方案**: 使用 `TextArea.BINDINGS` 添加自定义绑定而非覆盖默认

---

## 三、LangGraph / Agent 问题

### Q: Agent 上一轮被取消后下一轮对话报错或行为异常

**原因**: Checkpoint 中残留孤儿 `tool_calls` 未被清理

**解决方案**: `_sanitize_checkpoint()` 每轮输入前自动清理。检查是否所有路径都调用了该方法

---

### Q: LangGraph AsyncSqliteSaver 初始化失败

**原因**: `langgraph-checkpoint-sqlite` 需单独安装（langgraph 核心包不包含），且版本 3.0.3 有 API 变更

**解决方案**: 锁定版本 `langgraph-checkpoint-sqlite==3.0.3`。使用 `AsyncSqliteSaver.from_conn_string()` 初始化

---

### Q: HITL question_tool 导致重复中断弹窗

**原因**: 子 Agent 调用 `question_tool` 时，`question_handler` 可能重复触发 `interrupt`

**解决方案**: 将 `question_tool` 上移至 Supervisor 层，子 Agent 不再直接调用。Supervisor 统一管理 HITL 中断

---

### Q: GraphRecursionError — Agent 达到最大递归深度

**原因**: Agent 在 ReAct 循环中反复调用工具但无法收敛

**解决方案**:
1. 检查 Agent 的 System Prompt 是否有明确的任务边界
2. 通过 LangGraph 配置 `recursion_limit`
3. 确保工具返回的错误信息足够明确，让 LLM 能自我修正

---

### Q: _run_dev.py 必须通过 make dev 运行，直接运行报错

**原因**: `_run_dev.py` 依赖 `langgraph-cli[inmem]` 包和特定环境设置

**解决方案**: 始终使用 `make dev`（或 `make dev-subagents` / `make dev-workflow`）启动

---

## 四、工具系统问题

### Q: bash_tool 执行正常命令被拦截（allowed commands 检查失败）

**原因**: `is_allowed_command()` 按 `;`/`|`/`&&`/`||` 拆分命令，检查每个子命令首词是否在白名单中。环境变量赋值 `VAR=val cmd` 或复杂管道可能误判

**解决方案**: 使用 `ls`/`tree`/`grep` 专用工具替代 `bash` 执行文件操作

---

### Q: edit_tool 报错 old_str 在文件中不唯一

**原因**: `edit_tool` 要求 `old_str` 在文件中唯一，用于精准定位。匹配多处则拒绝执行

**解决方案**: 增加 `old_str` 的上下文行数，使其包含足够的周边代码以确保唯一性

---

### Q: todo_write 工具前后端字段名不匹配（title vs content）

**原因**: 前端 CopilotKit 和后端 LangChain 工具对 todo 项使用了不同字段名

**解决方案**: 统一使用 `content` 字段。检查 `todo_write_tool` 参数定义和前端 `useCopilotAction` 参数 schema 是否一致

---

### Q: web_search / web_crawl 返回空结果或报错

**原因**: API 密钥未配置或已过期

**解决方案**: 检查 `.env` 中的 `TAVILY_API_KEY` / `FIRECRAWL_API_KEY`

---

### Q: MCP 工具调用被意外阻断

**原因**: `SecurityGovernor` 的 `blocked_args` 正则匹配触发了阻断

**解决方案**: 查看审计日志 `.logs/mcp_audit/` 确认阻断原因。调整 `config.yaml` 中的 `mcp_security.policies` 放宽规则。**CRITICAL 级别永远硬拦不可放宽**

---

## 五、记忆系统问题

### Q: Mem0 记忆服务初始化失败

**原因**: Mem0 需要 OpenAI API 密钥用于 embeddings 和事实提取，密钥无效或未设置

**解决方案**: 确保 `.env` 中 `OPENAI_API_KEY` 已配置。初始化失败会降级为 disabled，不影响 Agent 基本功能。也可使用 `LocalMemoryProvider` 替代

---

### Q: 上下文压缩不触发或触发过于频繁

**原因**: 压缩阈值设置不当；或者状态机保护导致冷却期间跳过压缩

**解决方案**: 调整 `AgentProfile.context.threshold_percent`（默认 0.50）。检查压缩日志中的节省率和冷却状态

---

### Q: Qdrant Cloud 免费集群返回 404

**原因**: Qdrant Cloud 免费集群长期不活动会自动停用

**解决方案**: 登录 Qdrant Cloud 控制台重新激活集群。生产环境建议付费集群或本地实例

---

## 六、评测相关问题

### Q: LangSmith API 密钥失效导致 401 错误

**原因**: `LANGSMITH_API_KEY` 已过期或被撤销

**解决方案**: 更新 `.env` 中的 `LANGSMITH_API_KEY`。不需要时设 `LANGSMITH_TRACING=false`

---

### Q: 评测脚本因 LLM 服务余额不足失败

**原因**: API 账户余额不足或被限流

**解决方案**: 充值 API 账户或使用较小评测子集

---

### Q: 评测结果指标异常（如 Recall@5 全为 0）

**原因**: 检索评测的稠密代理配置与数据集不匹配，或 BM25 索引未正确构建

**解决方案**: 检查 `eval_retrieval` 脚本的数据集路径和索引构建逻辑

---

## 七、跨平台/编码问题

### Q: PowerShell Copy-Item 复制目录报错

**原因**: `Copy-Item` 对已存在的目录会报错，与 Unix `cp -r` 行为不同

**解决方案**: 使用 `-Force` 参数：`Copy-Item -Recurse -Force`

---

### Q: Hugging Face 模型/数据集下载失败

**原因**: 国内网络访问 Hugging Face 受限

**解决方案**: 设置 `HF_ENDPOINT=https://hf-mirror.com` 使用镜像站，或配置 HTTP 代理（端口 7897）

---

### Q: litellm LoggingWorker 异步安全警告

**原因**: litellm 的 `LoggingWorker` 在某些初始化顺序下触发异步安全警告

**解决方案**: 确保 litellm 在 asyncio 事件循环启动后初始化。如果仅为警告不影响功能，可设置 `PYTHONWARNINGS=ignore`

---

## 八、模型/API 相关问题

### Q: 模型调用超时或返回空响应

**原因**: API 响应时间超过配置的 `timeout`，或模型服务临时不可用

**解决方案**: 增加 `timeout` 值。Agent 会自动切换到 `fallback_models`

---

### Q: 豆包（Doubao）/ 火山引擎 ARK 模型调用失败

**原因**: API 端点 URL 或 API Key 配置不正确

**解决方案**: 火山引擎 ARK 端点格式为 `https://ark.cn-beijing.volces.com/api/v3`。LiteLLM 模型标识格式：`openai/doubao-seed-1-8-251228`
