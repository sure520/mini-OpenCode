---
creat_time:2026/7/30
update_time:2026/7/30
---
# P0 中间件架构标准化 — 完成记录

> 计划文档：`docs/dev-plan/P0_中间件架构标准化.md` ｜ 完成日期：2026-07-29

## 任务完成情况

| 任务 | 状态 | 说明 |
|------|------|------|
| T0.1 中间件接口标准化 | ✅ | stack.py 组装器 + 贡献能力启用 + MessageValidationMiddleware |
| T0.2 DeltaChannel 状态优化 | ✅ | langgraph 升级至 1.2.10，messages 通道增量化 |
| T0.3 BackendProtocol 文件抽象 | ✅ | 分层协议 + LocalBackend + SandboxBackend + 文件工具接入 |

## T0.1 中间件接口标准化

**新增/重构文件**：
- `agents/middleware/stack.py`（新增）：`build_middleware_stack()` 三段式组装（Base → 用户按名称替换/追加 → Tail），对齐 deepagents `_apply_custom_middleware`；`collect_middleware_tools()` 收集中间件贡献的工具
- `agents/middleware/message_validation.py`（重构）：新增 `MessageValidationMiddleware` 类（`awrap_model_call` 封装修复逻辑）；保留 `fix_incomplete_tool_calls` 函数供 `subagents_workflow.py` / `agent_controller.py` 既有调用点使用
- `agents/middleware/memory_middleware.py`：新增 `MemoryState(AgentState)`，通过 `state_schema` 类属性贡献 `memory_context` 字段（LangChain 工厂自动合并）
- `agents/coding_agent.py`：中间件组装改为 Base 层（Summarization/Memory/MessageValidation）+ Tail 层（Reflection/ToolResultOffload/ToolGuard），新增 `custom_middleware` 参数（P1 HarnessProfile 接入点）

## T0.2 DeltaChannel 状态优化

**依赖升级**（DeltaChannel 为 langgraph 1.2 新原语）：
- langgraph 1.0.6 → 1.2.10、langchain 1.2.4 → 1.3.14（与 deepagents 要求一致）、langgraph-checkpoint 4.0.0 → 4.1.1
- 附带修复：将 `docker`、`watchfiles`、`pandas`/`pyarrow`（eval-swebench extra）等实际被引用但未声明的依赖补入 `pyproject.toml`

**实现**（`agents/state.py`）：
- `_messages_delta_reducer`：移植 deepagents `_messages_reducer.py`（按 ID 去重 / RemoveMessage tombstone / REMOVE_ALL_MESSAGES 重置 / 原始 dict 强转）
- `CodingAgentState` 改继承 langchain `AgentState`，`messages` 使用 `DeltaChannel(reducer, snapshot_frequency=50)`

**实测性能**（`tests/bench/test_delta_performance.py`，InMemorySaver，100 轮）：
- 每步 checkpoint blob 为 sentinel（~4 字节），每 50 pregel step 一次全量快照
- **总存储量为全量快照基线的 3.8%**；剥离周期快照后增量曲线线性 R² > 0.95
- get_state 消息重建、reducer 语义（去重/删除/重置/强转）均有用例覆盖

## T0.3 BackendProtocol 文件抽象

**新增模块** `src/mini_opencode/backends/`：
- `protocol.py`：`BackendProtocol`（仅文件操作）+ `SandboxBackendProtocol`（继承并追加 `id`/`execute`/`aexecute`），`DirEntry`/`CommandResult` 数据类型
- `local.py`：`LocalBackend`（同步内核 + 异步协议门面）；`validate_local_path()` 统一路径安全校验（绝对路径/遍历符/越界检查）
- `sandbox.py`：`SandboxBackend` 组合现有 `SandboxExecutor` + sandbox_id，文件操作经容器内 shell（base64 编解码）实现

**文件工具接入**：
- `read`/`write`/`edit`：`TextEditor` 底层 IO 委托 `LocalBackend`（保留缓存与换行语义）
- `ls`/`tree`：目录枚举经 `backend.list_dir_sync()`（同时获得项目根目录越界防护）
- `grep`：保持 ripgrep 子进程实现（协议层无搜索原语；deepagents 将 grep 内置于协议，全量后端化留待 P2 多沙箱阶段）— **计划偏差，已知**

## 验收结果

| 标准 | 结果 |
|------|------|
| 全量测试（排除 integration/langsmith） | ✅ 1242 passed, 33 skipped, 0 failed |
| 新增测试 | 12（stack）+ 13（validation mw）+ 8（contributions）+ 13（delta bench）+ 10（protocol）+ 17（local backend）+ 11（sandbox backend）= 84 用例 |
| ruff（P0 改动范围） | ✅ 0 错误（残余 6 个 E402 在未改动的 main.py，既有豁免） |
| mypy（backends + stack + message_validation + state） | ✅ 0 错误 |
| DeltaChannel 性能 | ✅ 增量存储线性（R²>0.95），总量为全量基线 3.8% |
| 协议合规 | ✅ LocalBackend 满足 BackendProtocol 且无 execute；SandboxBackend 满足双协议 |

## 遗留事项

1. **`tests/test_langgraph_types.py`** — ✅ 已处理（2026-07-29）：实验脚本已迁移为 `scripts/langgraph_stream_demo.py`（密钥改读 `DASHSCOPE_API_KEY` 环境变量，适配 langgraph 1.2 stream 结构），原测试文件已删除。⚠️ 泄露的 Key 已随历史提交（f3a40ac）进入 git 历史，需到 DashScope 控制台作废。
2. **grep 全量后端化**：待 P2 多沙箱阶段与协议内置搜索原语一并实现。
3. **SandboxBackend 真实 Docker 集成测试**：本地仅 mock 单测；全量在云端 Linux 执行（按 README §执行环境约定）。
4. **文档交付**（middleware_spec.md / 迁移指南）：核心行为已在模块 docstring 中说明，独立规范文档可并入 P3 文档任务。
