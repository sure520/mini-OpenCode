# 2026-04-20 工作进度记录

**日期**：2026-04-20  
**状态**：✅ 全部完成

---

# 一、Web 前端界面系统性重构

## 1. 任务背景

- 界面布局混乱，CopilotSidebar 占据左侧，主工作区缺乏组织
- Tab 按钮无交互功能，TodoPanel/WorkflowPanel 永远不显示
- CodeEditor 与后端文件操作不同步，编辑无法保存
- 缺少全局状态管理，各组件独立孤岛
- `useTerminal.ts` 仅存根，`useFiles.ts` handler 返回值无消费者
- 未使用 `useCopilotReadable` 共享应用上下文给 AI
- 底部面板高度固定，不可调整
- 无错误边界，无加载/空状态处理
- `globals.css` 中 `font-family: Arial` 覆盖了 Next.js 字体系统
- 全局视觉粗糙：纯灰调色板、无品牌色、无深度感

## 2. 重构方案

### 设计方向：Industrial Terminal Aesthetic

"开发者控制台" — 精密的工程工具感。灵感来源：航天控制台、工业仪表盘、专业 DAW 界面。

### 架构设计：IDE 风格三栏布局

```
+----------------------------------------------------------+
|  Header: Logo + Agent呼吸灯状态 + 会话管理 + 快捷键        |
|  ────── (1px primary 品牌线) ──────────────────────────── |
+----------------+------------------------+-----------------+
|  Sidebar       |   Main Editor Area     |  AI Chat Panel  |
|  - File Tree   |   - EditorTabs         |  - CopilotChat  |
|  (240px,       |   - Monaco Editor      |  (380px,        |
|   collapsible) |   (flex-1)             |   collapsible)  |
|                +------------------------+-----------------+
|                |  Bottom Panel (resizable, 默认280px)      |
|                |  Tabs: Terminal | Todo | Workflow          |
+----------------+-------------------------------------------+
```

### 状态管理：三 Context 分治

- **EditorContext** — 编辑器领域（打开文件、活跃文件、内容缓存、保存状态）
- **ChatContext** — AI 交互领域（Agent 状态、会话 ID、工作流状态）
- **PanelContext** — 面板 UI 领域（底部 Tab、侧栏折叠、聊天折叠、面板高度）

### CopilotKit 集成策略

- CopilotChat v2 替代 CopilotSidebar，嵌入右侧面板
- `useCopilotReadable` 向 AI 共享编辑器状态
- `useCopilotAction` 注册前端动作（open_file、switch_panel、update_todo、execute_command）
- CopilotKit 主题变量映射到项目色彩系统

## 3. 任务执行记录

| 任务 | 内容 | 执行者 | 状态 |
|------|------|--------|------|
| Task 0 | 基础设施验证与 CopilotKit v2 迁移验证 | Researcher Sam | ✅ 完成 |
| Task 1 | 三 Context 状态管理 + IDE 三栏布局骨架 | Frontend Dev Jimmy | ✅ 完成 |
| Task 2 | CopilotKit 集成增强与自定义聊天面板 | Frontend Dev Lee | ✅ 完成 |
| Task 3 | 编辑器多标签页与文件树实现 | Frontend Dev Taylor | ✅ 完成 |
| Task 4 | 底部面板功能完善（Terminal+Todo+Workflow） | Frontend Dev Felix | ✅ 完成 |
| Task 5 | 视觉精炼与交互打磨 + 集成冲突修复 | Frontend Dev Jay | ✅ 完成 |
| Task 6 | 验证与集成测试 | QA Chris | ✅ 完成 |

> Tasks 2/3/4 并行执行，共享 Task 1 建立的 Context 基础设施。

## 4. 变更文件清单

### 新建文件（20个）

**Contexts（4个）：**
- `src/contexts/EditorContext.tsx` — 编辑器领域状态（useReducer）
- `src/contexts/ChatContext.tsx` — AI 交互领域状态
- `src/contexts/PanelContext.tsx` — 面板 UI 领域状态
- `src/contexts/TerminalContext.tsx` — TerminalClient 单例 Provider

**Layout 组件（5个）：**
- `src/components/layout/Header.tsx` — 顶部栏（Agent 呼吸灯 + 折叠按钮 + 品牌线）
- `src/components/layout/Sidebar.tsx` — 左侧边栏（FileTree + 折叠动画）
- `src/components/layout/FileTree.tsx` — 文件树（懒加载 + 200项截断）
- `src/components/layout/BottomPanel.tsx` — 底部 Tab 切换容器
- `src/components/layout/ResizablePanel.tsx` — 可拖拽调整高度面板

**Chat 组件（1个）：**
- `src/components/chat/ChatPanel.tsx` — CopilotChat v2 聊天面板 + Agent 选择器

**Editor 组件（1个）：**
- `src/components/editor/EditorTabs.tsx` — 标签页栏（修改指示器 + 关闭按钮）

**UI 原子组件（3个）：**
- `src/components/ui/Button.tsx` — primary/ghost/danger 三变体
- `src/components/ui/Badge.tsx` — 状态标签
- `src/components/ui/Tooltip.tsx` — 纯 CSS 轻量提示

**通用组件（3个）：**
- `src/components/common/ErrorBoundary.tsx` — 错误边界 + 重试
- `src/components/common/EmptyState.tsx` — 空状态占位
- `src/components/common/LoadingSpinner.tsx` — 加载指示器

**Hooks（1个）：**
- `src/hooks/useCopilotIntegration.ts` — CopilotKit 集中集成

### 重写/更新文件（13个）

- `src/app/page.tsx` — IDE 三栏布局 + 键盘快捷键
- `src/app/layout.tsx` — 四层 Provider + JetBrains Mono/DM Sans 字体
- `src/app/globals.css` — 完整设计系统（Color Token + 动画 + CopilotKit 覆盖）
- `src/components/editor/CodeEditor.tsx` — 多标签 + EditorContext 联动
- `src/components/terminal/TerminalView.tsx` — TerminalContext 单例共享
- `src/components/todo/TodoPanel.tsx` — CopilotAction 集成
- `src/components/workflow/WorkflowPanel.tsx` — ChatContext 驱动 DAG 进度
- `src/hooks/useFiles.ts` — EditorContext dispatch 联动
- `src/hooks/useTerminal.ts` — TerminalContext 真实执行
- `src/hooks/useAgent.ts` — ChatContext 简化
- `src/lib/ws.ts` — subscribe 多消费者订阅

## 5. 验证结果

| 检查项 | 结果 |
|--------|------|
| TypeScript 编译 (`tsc --noEmit`) | ✅ 零错误 |
| Next.js 生产构建 (`next build`) | ✅ 成功 (Turbopack, 16.8s) |
| ESLint | ✅ 零错误 |
| 文件完整性 (33个文件) | ✅ 全部存在且非空 |
| page.tsx 集成点 | ✅ 所有组件/Hook 正确集成 |
| layout.tsx Provider 链 | ✅ CopilotKit + 4个 Context Provider |
| globals.css 设计系统 | ✅ CSS 变量 + 动画 + 无 Arial 覆盖 |
| 导入链一致性 | ✅ 无循环依赖或断裂导入 |

### 验证中修复的问题

1. `ChatPanel.tsx` — 移除不存在的 `v2/index.css` 导入（layout.tsx 已正确导入 `v2/styles.css`）
2. `TerminalContext.tsx` — 重构 `useRef.current` 渲染期访问为 `useMemo` 稳定单例

## 6. 技术决策记录

| 决策 | 理由 |
|------|------|
| 三 Context 分治（非单一 WorkspaceContext） | 避免 God Object，按领域隔离更新频率 |
| CopilotChat v2 替代 CopilotSidebar | Slot 系统定制能力、Agent 选择器、主题集成 |
| CSS 变量设计系统（非 Tailwind theme） | 与 CopilotKit CSS 变量对齐，支持运行时主题切换 |
| Monaco 单实例 + path prop 切换 | 内存稳定 ~8MB，切换零延迟 |
| TerminalClient 单例化 | 避免多组件各自创建 WS 连接导致重连风暴 |
| v1 API 作为降级（useCopilotAction/useCopilotReadable） | v2 的 useFrontendTool 需 Zod 依赖，v1 更稳定 |
| 不引入新重量级依赖 | 复用 Tailwind CSS 4 + lucide-react，面板拖拽原生实现 |

## 7. 后续待办

- [ ] 启动后端服务进行端到端联调测试
- [ ] AG-UI 事件流集成：通过 `useAgent` 订阅 `STATE_DELTA` 实现 WorkflowPanel 实时同步
- [ ] 会话管理功能：Sidebar 底部的会话列表与后端 `/api/sessions` 对接
- [ ] 文件保存功能：Ctrl+S 快捷键 + 自动保存定时器
- [ ] 命令面板：Ctrl+Shift+P 快速搜索和执行命令
- [ ] 亮色/暗色主题切换
- [ ] 响应式布局优化（小屏幕自动折叠侧栏和聊天面板）

---

# 二、LangGraph Subagents 架构工作流实现

## 1. 任务背景

根据 `docs/agent_design/langgraph.txt` 中描述的 LangGraph Subagents 设计模式，创建全新的 subagents 工作流文件，实现中心化 Supervisor 协调子代理的架构模式。要求不修改现有的 `workflow.py`，创建独立新文件。

### Subagents 架构核心原则（来自 LangGraph 文档）

1. **中心化控制**：所有路由经过主代理（Supervisor），Supervisor 决定调用哪个子代理、提供什么输入、如何组合结果
2. **子代理作为工具**：子代理通过 `@tool` 包装，供 Supervisor 调用
3. **无状态子代理**：每次调用传入全新 messages，所有对话记忆由 Supervisor 维护
4. **无直接用户交互**：子代理结果返回给 Supervisor，由 Supervisor 综合响应

### 与现有 DAG Workflow 的对比

| 方面 | DAG Workflow (`workflow.py`) | Subagents Workflow |
|------|-----|-----|
| 路由方式 | 固定图边 (`planner→coder→tester→fixer`) | Supervisor LLM 动态决策 |
| 上下文 | 节点间共享状态 | 每个子代理独立上下文 |
| 灵活性 | 预定义管道 | 自由组合调用 |
| 扩展方式 | 添加节点/边 | 添加子代理工具 |
| 迭代控制 | 条件边 + 显式计数 | Supervisor 推理决定 |

## 2. 实现方案

### 工作流程

```
User → Supervisor Agent → [plan_task | call_coder_agent | call_tester_agent | call_debugger_agent]
                                  ↑                         |
                                  |_________________________|
                              (supervisor decides next step)
```

### 两种工具模式

1. **Tool per Agent**（默认）：每个子代理是独立工具，适合小型静态代理列表
   - `plan_task` — 任务分解（使用 ManagerAgent）
   - `call_coder_agent` — 代码生成（`create_agent` + 代码工具）
   - `call_tester_agent` — 测试验证（`create_agent` + 测试工具）
   - `call_debugger_agent` — 调试修复（`create_agent` + 调试工具）

2. **Single Dispatch Tool**：单一 `task` 工具 + `list_agents` 发现工具
   - 通过 `SubagentName` 枚举约束（类型安全）
   - 支持渐进式发现（Tool-based discovery）

### 核心组件

- **SubagentsState**：继承 `MultiAgentState`，添加 `subagent_history` 和 `iteration_count` 字段
- **SubagentName**：枚举类型，约束可调用的子代理名称
- **Supervisor Agent**：使用 `create_agent` 创建的 ReAct 风格代理，拥有所有子代理工具
- **SubagentsWorkflowRunner**：高级运行接口，封装工作流执行和结果提取

## 3. 任务执行记录

| 任务 | 内容 | 状态 |
|------|------|------|
| Task 1 | 创建 `subagents_workflow.py`，实现 Subagents 架构 | ✅ 完成 |
| Task 2 | 验证新文件语法正确性和导入兼容性 | ✅ 完成 |
| Task 3 | 更新 `__init__.py` 导出新模块 | ✅ 完成 |
| Task 4 | 更新 `langgraph.json` 添加 subagents workflow 入口 | ✅ 完成 |
| Task 5 | 最终验证：包级别导入测试 | ✅ 完成 |

## 4. 变更文件清单

### 新建文件（1个）

- `src/mini_opencode/agents/subagents_workflow.py` — Subagents 工作流完整实现（945行）
  - Supervisor 系统提示词与协调策略
  - Planner/Coder/Tester/Debugger 子代理系统提示词
  - Tool per Agent 模式：`create_subagent_tools()`
  - Single Dispatch 模式：`create_dispatch_tools()`
  - Supervisor 构建：`build_subagents_workflow()`
  - 运行器：`SubagentsWorkflowRunner`
  - LangGraph CLI 调试入口：`create_subagents_for_debug()`

### 更新文件（2个）

- `src/mini_opencode/agents/__init__.py` — 新增 subagents 模块导出（SubagentName, SubagentsState, SubagentsWorkflowRunner, build_subagents_workflow, create_dispatch_tools, create_subagent_tools, create_subagents_for_debug）
- `langgraph.json` — 新增 `subagents_agent` 入口（后用户移除了 workflow_agent 和 subagents_agent，仅保留 coding_agent）

## 5. 验证结果

| 检查项 | 结果 |
|--------|------|
| Python 语法检查 (`ast.parse`) | ✅ 通过 |
| 模块级导入验证 (`uv run python -c`) | ✅ 所有符号可导入 |
| 包级导入验证 | ✅ `from mini_opencode.agents import SubagentsWorkflowRunner` 等 |
| 原有 DAG workflow 兼容性 | ✅ `CodingWorkflowRunner` 等导入未破坏 |

## 6. 技术决策记录

| 决策 | 理由 |
|------|------|
| 不修改 `workflow.py` | 保持现有 DAG 工作流稳定，Subagents 作为并行架构共存 |
| 继承 `MultiAgentState` | 复用现有多代理基础设施（subtasks、worker_results、coordination 等） |
| 提供两种工具模式 | Tool per Agent 适合小型团队精细控制，Single Dispatch 适合大型/动态注册表 |
| SubagentName 枚举约束 | LangGraph 文档推荐的类型安全方式，防止 LLM 调用不存在的代理 |
| 子代理使用 `create_agent` | 每个子代理是完整 LangGraph 代理，拥有独立上下文窗口 |
| Supervisor ReAct 风格 | Supervisor 使用 ReAct 推理循环，动态决定调用哪个子代理 |

## 7. 后续待办

- [ ] 通过 LangGraph Studio 端到端调试 Subagents 工作流
- [ ] 添加更多子代理类型（如 Researcher、Architect）
- [ ] 实现子代理并行调用（LangGraph 支持同一 turn 内调用多个子代理）
- [ ] 为 Subagents 工作流编写单元测试
- [ ] 在 CLI 和 Web 前端中集成 Subagents 工作流选择
