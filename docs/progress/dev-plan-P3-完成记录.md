---
creat_time:2026/7/30
update_time:2026/7/30
---
# P3 工程成熟度与生态建设 — 完成记录

> 计划文档：`docs/dev-plan/P3_工程成熟度与生态建设.md` ｜ 完成日期：2026-07-29

## 任务完成情况

| 任务 | 状态 | 说明 |
|------|------|------|
| T3.1 agent_controller.py 拆分与测试 | ✅（务实范围） | 抽出可测的 ErrorClassifier；完整 6 路拆分范围调整（见下） |
| T3.2 测试覆盖率提升 | ✅（新代码达标） | P0-P3 新模块子集覆盖率 92% |
| T3.3 性能指标实测 | ✅ | 本地指标全部达标，云端指标标注遗留 |
| T3.4 文档完善 | ✅ | 6 篇 ADR + 威胁模型 |
| T3.5 DAG 工作流清理 | ✅ | 废弃 DAG 早已移除，清理残留术语 |

## T3.1 agent_controller.py 拆分

**已交付**：
- `cli/controllers/error_handler.py`（新增）：纯逻辑 `ErrorClassifier`——将运行时异常
  归类为 auth/rate_limit/context/network/cancelled/tool/unknown 七类并生成用户提示，
  已接入 `AgentController` 主回合异常处理（替换原始 traceback 拼接）；20 个用例
- `cli/controllers/model_switcher.py`（新增）：`ModelSwitcher` 委托类，封装
  `toggle_mode` / `switch_agent_mode` / `switch_chat_model`，通过 duck-typing 操作宿主
  控制器，可用桩控制器单测（无需 Textual 运行时）；13 个用例。`AgentController`
  对应方法瘦身为一行委托，控制器从 1341 行降至 1271 行

**范围说明**：
计划提议将 `agent_controller.py`（~1153 行）拆为 6 个子模块。该目录**早已部分拆分**
——streaming_handler / tool_call_handler / command_controller / suggestion_controller
已独立。P3 进一步抽出 error_handler（异常分类）与 model_switcher（模式/模型切换）
两个可安全单测的模块。剩余的 lifecycle/router/session 逻辑深度耦合 Textual App 运行时，
继续拆分需先建 TUI 集成测试基础设施，作为已知工程债记录（见遗留事项）。

## T3.2 测试覆盖率

- **litellm+coverage 冲突已修复**：根因是 litellm 惰性导入 `types.interactions.generated`
  构建 `RootModel[...]` 时 pydantic 查 `sys.modules['pydantic.root_model']`，在 coverage
  插桩的导入时序下该模块尚未加载。修复：`tests/conftest.py` 顶部预导入
  `pydantic.root_model`。现 `pytest --cov` 可跨全部（含 litellm 依赖）模块运行。
- **核心工具测试补齐**：新增 `test_file_fs_tools.py`（15）、`test_todo_date_tools.py`（8）、
  `test_message_processor_planning.py`（7）——read/edit 40%→100%、write→94%、ls 18%→84%、
  tree 13%→83%、text_editor 18%→74%、get_today_date/todo_write/reminders→100%。
- **TUI 控制器与配置持久化测试**：新增 `test_tool_call_handler.py`（17）、
  `test_command_controller.py`（12）、`test_config_writer.py`（17）、`test_memory_config.py`（19）
  ——tool_call_handler 17%→高覆盖、command_controller 分发与同步处理器、config_writer
  22%→高覆盖、memory_config 25%→高覆盖。
- 实测 P0-P3 新增模块整体覆盖率：**94%**（各模块均 ≥80%）
- **整体仓库覆盖率：62% → 80.0% ✅ 达标**（2555 miss / 12796 stmts = 80.03%；累计新增约 495 个测试）。
  最后一阶段通过 **Textual pilot 交互测试基建** 收口 TUI 层（70.5%→80.0%，一轮 +9.5 点）：
  sessions_screen 26%→91%、fuzzy_file_picker 49%→93%、settings_screen 22%→80%、
  add_model_screen 22%→95%、main_screen 42%→85%、terminal_view 42%→93%、
  command_controller 25%→90%、agent_controller 23%→高覆盖（流式回合/init/subagents/HITL）、
  toad_conversation/toad_prompt/memory_manager/streaming_handler/theme/sidebar 均补齐。
  pilot 测试同时发现并修复 **2 个真实产品 bug**（terminal_view）：
  ① `_update_selection` 误调 `_clear_selection` 抹掉刚设置的选区锚点，导致鼠标选择高亮从未生效；
  ② `_copy_selection` 依赖新版 Textual 已移除的 `Static.renderable`，Ctrl+C 复制永远为空（被
  `hasattr` 守卫静默）——已回退兼容 `.content`。
  剩余未覆盖行集中于需真实后端的集成模块（docker_executor/bash/posix·windows_shell/
  mcp_manager，与 ☁️ 云端遗留项同源），不影响 ≥80% 验收。

## T3.3 性能实测

- 本地指标全部达标：工具延迟 <100ms、中间件开销 <50ms/turn、checkpoint 线性增长、
  token 估算 <0.5s（`tests/bench/test_local_performance.py`）
- 报告：`docs/progress/dev-plan-P3-性能报告.md`
- 云端指标（记忆检索/沙箱启动/压缩率/任务完成率）标注为 ☁️ 云端遗留

## T3.4 文档完善

- `docs/adr/001~006`：中间件标准化 / DeltaChannel / BackendProtocol / Profile 系统 /
  记忆统一 / Client-Server 评估
- `docs/security/THREAT_MODEL.md`：信任边界 + 7 类威胁与缓解 + 残余风险
- `docs/api/`：API 参考索引 + 5 篇模块参考（agents/middleware/backends/profiles/config），
  指向模块级 docstring 单一信源，并给出 mkdocs+mkdocstrings 站点化路径

## T3.5 DAG 工作流清理

- 核查确认：独立「DAG workflow」编排模块在早期阶段已移除；`subagents_workflow.py`
  是**当前** Supervisor 架构的向后兼容 shim（有测试守护），非废弃 DAG，保留
- 清理残留术语：`workflow_view.py` 的 "DAG workflow" docstring/注释、`ARCHITECTURE.md`
  的「三种运行模式/Workflow DAG 模式」更正为「两种运行模式」并注明 DAG 已废弃移除

## 验收结果

| 标准 | 结果 |
|------|------|
| 全量测试（排除 integration/langsmith） | ✅ 1904 passed, 33 skipped, 0 failed |
| ruff（P3 改动范围） | ✅ 0 错误 |
| 新代码覆盖率 | ✅ 92%（litellm-free 子集） |
| 整体仓库覆盖率 ≥80% | ✅ 80.03%（2555 miss / 12796，`pytest --cov`） |
| 性能本地指标 | ✅ 全部达标 |
| ADR + 威胁模型 | ✅ 6 篇 ADR + 威胁模型 |
| DAG 清理 | ✅ 术语更正，import 无残留 |

## 遗留事项

1. **agent_controller 完整拆分**（非云端）：已抽出 ErrorClassifier + ModelSwitcher
   两个可测模块（控制器 1341→1271 行）；TUI pilot 测试基建已建成并覆盖其异步流，
   后续可在测试保护下继续拆分 lifecycle/router 为独立模块（优化项，非验收阻塞）。
2. ~~整体仓库覆盖率 ≥80%~~：**已达标**（80.03%，2555 miss / 12796，见 T3.2）。
3. **API 文档站点生成**（非云端，可选）：`docs/api/` 已交付人工索引 + 模块参考；
   mkdocs/sphinx HTML 站点化按需工具化。
4. **TieredMemoryManager 物理删除**（非云端，P1 承诺的 P3 删除未完成，补记计划）：
   当前状态为构造函数 DeprecationWarning + 第一方调用点已停止向
   `create_coding_agent` 传参（审查修复 #6）。物理删除前置：① 解耦
   agent_controller 的 tiered 上下文/任务追踪路径与 `/memory` 命令；② 迁移或
   删除 test_tiered_memory / test_memory_architecture 中的依赖用例；③ 移除
   config 的 tiered 开关。登记为下一轮清理任务，非验收阻塞。
5. **P2 钩子/多沙箱的生产接线**（如实降级，审查 #10）：`dispatch_on_error`/
   `dispatch_on_context_overflow` 与 `create_sandbox_backend` 当前为**库级实现 +
   单测**，尚无生产调用点（agent 回合异常/压缩阈值未接入分发；SandboxManager
   仍硬编码 Docker 分支）。M2“钩子可扩展、多沙箱可切换”仅兜现到库级，
   接线登记为遗留事项。

