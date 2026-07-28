# mini-OpenCode 系统性改进工作追踪

> 创建时间: 2026-06-12
> 状态: 已完成 (全部 15 项)

## 阶段一：P0 关键安全与功能修复

| # | 改进项 | 文件 | 状态 |
|---|--------|------|------|
| 1 | Bash 命令白名单绕过修复 | `src/mini_opencode/tools/terminal/bash.py` | ✅ 已完成 |
| 2 | Flat Memory `get_memory_context()` 同步/异步不匹配 | `src/mini_opencode/services/memory_service.py` | ✅ 已完成 |
| 3 | `SessionManager.save_state()` 异常静默吞掉 | `src/mini_opencode/services/session_manager.py` | ✅ 已完成 |

## 阶段二：P1 代码质量修复

| # | 改进项 | 文件 | 状态 |
|---|--------|------|------|
| 4 | Ruff 287 个 lint 错误自动修复 | 全局 | ✅ 已完成 |
| 5 | `create_coding_agent()` 可变默认参数 | `src/mini_opencode/agents/coding_agent.py` | ✅ 已完成 |
| 6 | `text_editor.py` 路径验证边界问题 | `src/mini_opencode/tools/file/text_editor.py` | ✅ 已完成 |
| 7 | `pyproject.toml` ruff 配置迁移到 lint 段 | `pyproject.toml` | ✅ 已完成 |

## 阶段三：P2 功能增强

| # | 改进项 | 状态 |
|---|--------|------|
| 8 | Token/Cost 追踪与展示 | ✅ 已完成 |
| 9 | Graceful Shutdown 机制 | ✅ 已完成 |
| 10 | Tool 执行错误恢复增强 | ✅ 已完成 |

## 阶段四：P3 体验与测试

| # | 改进项 | 状态 |
|---|--------|------|
| 11 | 对话导出功能 (Markdown/JSON) | ✅ 已完成 |
| 12 | MCP Server 热重载增强 | ✅ 已完成 |
| 13 | 测试覆盖盲区补充 | ✅ 已完成 |
| 14 | 结构化日志查询/过滤 | ✅ 已完成 |
| 15 | Skills 系统版本与依赖管理 | ✅ 已完成 |

---

## 工作日志

### 2026-06-12 阶段四（部分）完成

**#11 对话导出功能 (Markdown/JSON)**
- 新建 `src/mini_opencode/services/conversation_exporter.py`: 无状态导出工具类
  - `to_markdown()`: 将会话转为可读 Markdown，ToolMessage 用 `<details>` 折叠（截断 200 字符）
  - `to_json()`: 结构化 JSON 输出，自定义 schema（role/content/tool_calls/status），不完全依赖 LangChain 内部格式
  - `export_to_file()`: 写入 `project_root/exports/export_{session_id}_{timestamp}.{md|json}`
  - 支持 multimodal content 提取（list → 首个 text 段）
- `command_controller.py`: 新增 `/export [md|json]` 斜杠命令
  - 从 `agent.aget_state()` 获取当前会话消息
  - 默认格式 Markdown，支持 `/export json`
  - 导出完成后在 ToadConversation 显示文件路径
- 验证: 导入测试 + Markdown/JSON 格式输出 + 文件写入测试全部通过

**#12 MCP Server 热重载增强**
- `mcp_manager.py` 连接生命周期修复:
  - 新增 `_close_client()`: 安全关闭旧 MCP 客户端连接（探测 `__aexit__`/`close` 方法）
  - `load_tools()` 改为先调用 `_close_client()` 再创建新 `MultiServerMCPClient`，避免连接泄漏
  - `close()` 也使用 `_close_client()` 统一释放
- Server 级 Diff 检测:
  - 新增 `_last_servers` 字段缓存上次加载的 server 配置
  - `_compute_server_fingerprints()`: 对每个 server 配置计算 MD5 指纹
  - `get_reload_diff()`: 对比当前配置与缓存，返回 added/removed/changed/unchanged
- `/mcp-reload` 增强反馈:
  - `agent_controller.reload_mcp_tools()` 调用 `get_reload_diff()` 显示 +Added/-Removed/~Changed
  - 无变化时提示 "(no config changes detected)"
- 新增 `/mcp-status` 命令:
  - `agent_controller.show_mcp_status()`: 显示已配置 server 列表、transport、已加载工具数、config watch 状态
- `_watch_config()` 增强:
  - 配置文件 mtime 变化后，额外对比 `mcp_servers` 配置内容是否实际变化
  - 仅在 server 配置真正变化时才触发 reload，避免无关配置修改引起不必要重载
- 验证: ruff check 全项目 0 错误 + fingerprint/diff 单元测试通过

### 2026-06-12 阶段四（剩余）完成

**#13 测试覆盖盲区补充**
- 新建 `tests/test_conversation_exporter.py`: 21 个测试覆盖 `to_markdown()`/`to_json()`/`export_to_file()`/`_extract_text()`
- 新建 `tests/test_token_tracker.py`: 14 个测试覆盖 TokenUsage/TokenTracker/Singleton，使用 `unittest.mock.patch` 隔离 config 依赖
- 新建 `tests/test_tool_error_enhancer.py`: 13 个测试覆盖 `enhance_tool_error()`/`is_error_context_enabled()`/`get_tool_hint()`
- 共 48 个单元测试，全部通过

**#14 结构化日志查询/过滤**
- 新建 `src/mini_opencode/services/log_query.py`: LogQueryService 解析 structlog JSON 日志文件
  - `LogEntry` dataclass: matches(level/keyword/logger_name) + format_compact() 单行摘要
  - `LogQueryService.query()`: 支持 level/keyword/logger_name 过滤 + limit/tail 分页
  - `list_files()`: 列出可用日志文件及元数据 (name/size_kb/line_count)
  - `get_summary()`: 汇总日志目录信息
- `command_controller.py`: 新增 `/logs` 斜杠命令
  - 支持 `/logs [keyword] [--level L] [--file F] [--list]`
  - 从 `logging_config.LOG_DIR` 读取日志目录
- 新建 `tests/test_log_query.py`: 19 个测试覆盖 LogEntry/LogQueryService 全部方法
- 验证: ruff check 0 错误 + 19 tests passed

**#15 Skills 系统版本与依赖管理**
- 扩展 `src/mini_opencode/models/skill.py`:
  - 新增 `version: str` 字段 (默认空字符串，语义化版本)
  - 新增 `dependencies: list[str]` 字段 (其他 skill 名称列表)
  - 新增 `format_info()` 方法: 人类可读的 skill 摘要
- 增强 `src/mini_opencode/skills/parser.py`:
  - 解析 YAML frontmatter 中 `version` 和 `dependencies` 字段
  - `_parse_dependencies()`: 支持简单字符串/版本化规格/字典三种格式
- 新建 `src/mini_opencode/skills/dependency_checker.py`:
  - `validate_skills()`: 检测缺失依赖 + 循环依赖
  - `get_load_order()`: 拓扑排序确定加载顺序 (依赖优先)
  - `DependencyReport`: 验证报告，含 `format_report()` 展示
- `command_controller.py`: 新增 `/skills` 斜杠命令
  - 列出所有已加载 skill (名称/版本/依赖/描述)
  - 显示拓扑加载顺序
  - 展示依赖验证报告 (缺失依赖/循环依赖)
- 更新 `skills/__init__.py`: 导出 `validate_skills`
- 新建 `tests/test_skills_system.py`: 25 个测试覆盖 Skill 模型/Parser/DependencyChecker/LoadOrder
- 验证: ruff check 0 错误 + 25 tests passed

---

### 2026-06-12 阶段三完成

**#8 Token/Cost 追踪与展示**
- 新建 `src/mini_opencode/services/token_tracker.py`: 单例 TokenTracker，累积 token 统计 + 成本估算
  - 内置 DeepSeek/Kimi/Qwen 主要模型价格表，可通过 config.yaml 覆盖
  - Context window 使用率计算 + 80% 阈值警告
- Agent Loop 集成: 在 `_handle_single_agent_input()` 和 `_process_updates_chunk()` 中提取 `AIMessage.usage_metadata`
- 新建 `src/mini_opencode/cli/components/toad/status_bar.py`: 底部状态栏组件 (Tokens/Cost/Model/Ctx%)
- `main_screen.py`: 在 Footer 上方挂载 StatusBar
- `agent_controller.py`: 每轮结束调用 `_update_status_bar()` 刷新统计
- `config.yaml`: 新增 `token_tracking` 配置段

**#9 Graceful Shutdown 机制**
- `app.py`: 新增信号处理系统
  - `_register_signal_handlers()`: 在 `on_mount()` 中注册 SIGINT/SIGTERM (Linux/macOS via `loop.add_signal_handler`)
  - `_on_shutdown_signal()`: 第一次信号→取消 agent + 标记 shutdown_requested；第二次→强制退出
  - `_graceful_exit()`: save_current_history → cleanup → exit
  - Windows 降级: `add_signal_handler` 不支持 Windows，回退到 Textual 内置 Ctrl+C
- `agent_controller.py`: `handle_user_input()` 的 finally 块检查 `_shutdown_requested`，触发 `_graceful_exit()`

**#10 Tool 执行错误恢复增强**
- 新建 `src/mini_opencode/agents/middleware/tool_error_enhancer.py`:
  - `enhance_tool_error()`: 仅对 `status=="error"` 的 ToolMessage 添加结构化错误上下文 + 工具特定恢复提示
  - 支持 bash/edit/write/read/grep/web_crawl/web_search 工具的定制化提示
- `agent_controller.py`: 在 `process_tool_message()` 前调用 `enhance_tool_error()` 增强错误消息
- `agents/workflow.py`: CodingWorkflowRunner.run() 添加 `asyncio.wait_for` 超时熔断
  - 超时后返回结构化错误状态，不会崩溃
  - 超时时间从 `config.yaml` `workflow.timeout_seconds` 读取（默认 300s）
- `config.yaml`: 新增 `workflow.tool_retry.error_context` 配置项

---

### 2026-06-12 阶段二完成

**#4 Ruff lint 修复**
- 287 个错误 → 0 个错误
- `ruff check --fix --unsafe-fixes` 自动修复 136 个（unused imports, whitespace 等）
- `line-length` 从 88 调整为 120（更实用的现代标准）
- 手动修复 8 个 E501 行过长问题（涉及 subagents_workflow.py、manager_agent.py、code_view.py、agent_controller.py、text_editor.py）
- 移除 multimodal/__init__.py 中未使用的 mimetypes/os 导入
- 将 models/__init__.py 的 re-export 符号加入 `__all__`

**#5 create_coding_agent() 可变默认参数**
- `plugin_tools: list[BaseTool] = []` → `plugin_tools: list[BaseTool] | None = None`
- 函数体内部添加 `plugin_tools = plugin_tools or []`

**#6 text_editor.py 路径验证边界问题**
- 移除 `resolved_path != path` 粗略比较（在 Windows 短文件名场景下会误拒）
- 保留 `..` 检测 + `resolve()` + `is_relative_to()` 的安全检查

**#7 pyproject.toml ruff 配置迁移**
- `select` 从 `[tool.ruff]` 迁移到 `[tool.ruff.lint]`（解决 ruff 废弃警告）
- `line-length` 和 `target-version` 保留在 `[tool.ruff]` 下

---

### 2026-06-12 阶段一完成

**#1 Bash 命令白名单绕过修复**
- 文件: `src/mini_opencode/tools/terminal/bash.py` `is_allowed_command()`
- 修改: 按 `;`/`|`/`&&`/`||` 拆分命令链，逐段校验每个子命令的首词是否在白名单内；额外支持环境变量赋值跳过
- 验证: `ls; powershell -Command bad` → blocked; `echo hello && ls` → allowed

**#2 Flat Memory get_memory_context() 同步/异步修复**
- 文件: `src/mini_opencode/services/memory_service.py`
- 修改: `def get_memory_context` → `async def get_memory_context`，内部直接 `await self.search_relevant_memories()`，移除 `run_coroutine_threadsafe` 反模式
- 调用方 `agent_controller.py` 已使用 `await`，无需修改

**#3 SessionManager.save_state() 异常处理**
- 文件: `src/mini_opencode/services/session_manager.py`
- 修改: `except Exception: pass` → `except Exception as e: _log.warning("save_state_failed", ...)`
