# Web 前端界面系统性重构方案

## 现状问题总结

当前前端存在以下核心问题：
- Tab 按钮无交互功能，TodoPanel/WorkflowPanel 永远不显示
- CodeEditor 与后端文件操作不同步
- 缺少全局状态管理，各组件独立孤岛
- `useTerminal.ts` 仅存根，`useFiles.ts` 部分实现但返回值无消费者
- 未使用 `useCopilotReadable` 共享应用上下文给 AI
- CopilotSidebar 布局单一，不够 IDE 化
- 底部面板高度固定，不可调整
- 无错误边界，无加载/空状态处理
- `globals.css` L25 用 `font-family: Arial` 覆盖了 Next.js 加载的 Geist 字体
- `MessageItem.tsx` 和 `ToolCallView.tsx` 已实现但未被任何组件引用
- 全局视觉粗糙：纯灰调色板、无品牌色、无深度感、状态用文字字符代替图标

## 设计方向：Industrial Terminal Aesthetic

### 核心概念

**"开发者控制台"** — 不是花哨的 AI 产品，而是精密的工程工具。
灵感来源：航天控制台、工业仪表盘、专业 DAW 界面。
每一个像素都为信息密度和操作效率服务。

### 视觉关键词

`精密` `暗色` `高对比` `信息密度` `技术感`

### 字体系统

| 用途 | 字体 | 理由 |
|------|------|------|
| **Display/标题** | JetBrains Mono | 代码工具身份，等宽字体暗示技术精度 |
| **Body/UI** | DM Sans | 几何无衬线，比 Inter 更有辨识度，阅读舒适 |
| **代码/终端** | JetBrains Mono | 与标题统一，避免字体切换干扰 |

> ⚠️ **关键修复**：必须删除 `globals.css` 中的 `font-family: Arial` 行，让 Next.js font 系统正常工作。

### 色彩系统（Color Token）

```css
:root {
  /* === 品牌色 === */
  --color-primary: #0ea5e9;         /* sky-500, 主交互色 - 智能蓝 */
  --color-primary-dim: #0369a1;     /* sky-700, 低对比主色 */
  --color-accent: #f59e0b;          /* amber-500, AI状态高亮 - 警示琥珀 */
  --color-accent-dim: #92400e;      /* amber-800, 低对比强调色 */

  /* === 表面层级 === */
  --color-surface-0: #030712;       /* 最深层 - 背景底色 */
  --color-surface-1: #0f172a;       /* 面板底色 */
  --color-surface-2: #1e293b;       /* 卡片/输入/Tab */
  --color-surface-3: #334155;       /* Hover/活跃/分割线 */

  /* === 文字层级 === */
  --color-text-primary: #f1f5f9;    /* 主要文字 */
  --color-text-secondary: #94a3b8;  /* 次要文字 */
  --color-text-muted: #64748b;      /* 弱化文字 */
  --color-text-inverse: #0f172a;    /* 反色文字（用于primary背景） */

  /* === 语义色 === */
  --color-success: #22c55e;         /* green-500 */
  --color-warning: #eab308;         /* yellow-500 */
  --color-error: #ef4444;           /* red-500 */
  --color-info: #3b82f6;            /* blue-500 */

  /* === 间距 === */
  --spacing-xs: 4px;
  --spacing-sm: 8px;
  --spacing-md: 12px;
  --spacing-lg: 16px;
  --spacing-xl: 24px;

  /* === 圆角 === */
  --radius-sm: 4px;
  --radius-md: 6px;
  --radius-lg: 8px;

  /* === 过渡 === */
  --transition-fast: 150ms ease-out;
  --transition-normal: 200ms ease-out;
  --transition-slow: 300ms ease-out;

  /* === 阴影 === */
  --shadow-inset: inset 0 1px 2px rgba(0,0,0,0.3);
  --shadow-elevated: 0 4px 12px rgba(0,0,0,0.5);
  --shadow-glow: 0 0 12px rgba(14,165,233,0.15);
}
```

### 动效规范

| 场景 | 时长 | 缓动 | 实现 |
|------|------|------|------|
| Tab 切换 | 200ms | ease-out | CSS transition |
| 面板折叠/展开 | 300ms | cubic-bezier(0.4,0,0.2,1) | CSS transition |
| AI 思考状态 | 持续 | ease-in-out | CSS keyframe 呼吸灯 |
| 文件树展开 | 200ms | ease-out | CSS transition + grid rows |
| 面板拖拽 | 实时 | - | JS mousedown/move |
| 页面加载 | 600ms | staggered | CSS animation + delay |

### 深度与氛围

- **面板分割**：1px 渐变线（`background: linear-gradient(90deg, transparent, var(--color-surface-3), transparent)`）
- **Header 底线**：1px solid `var(--color-primary)` 半透明 — 品牌标识
- **活跃元素光晕**：`box-shadow: var(--shadow-glow)` — 选中Tab/焦点输入框
- **表面层级差**：相邻面板 surface 差至少 1 级，制造视觉纵深
- **Terminal 背景**：比 surface-0 更深一级的纯黑，模拟 CRT 屏幕

## 新架构设计

### 布局方案：三栏 IDE 风格

```
+----------------------------------------------------------+
|  Header: Logo + 项目名 | Agent状态 | 会话管理 | 快捷键提示  |
|  ────── (1px primary 品牌线) ─────────────────────────── |
+----------------+------------------------+-----------------+
|                |                        |                 |
|  Sidebar       |   Main Editor Area     |  AI Chat Panel  |
|  - File Tree   |   - EditorTabs         |  - CopilotChat  |
|  - Sessions    |   - Monaco Editor      |  - ToolCalls    |
|                |   - Breadcrumb         |  - AgentStatus  |
|  (240px,       |   (flex-1)             |  (380px,        |
|   collapsible) |                        |   collapsible)  |
|                +------------------------+-----------------+
|                |  Bottom Panel (resizable, 默认280px)      |
|                |  Tabs: Terminal | Todo | Workflow          |
+----------------+-------------------------------------------+
```

### 状态管理：三 Context 分治

拆分为三个独立 Context，避免 God Object：

**1. EditorContext** — 编辑器领域
- `activeFile`: 当前编辑文件路径
- `openFiles`: 打开的文件标签列表
- `fileContents`: 已加载文件内容缓存（Map<path, content>）
- `unsavedChanges`: 未保存变更标记

**2. ChatContext** — AI 交互领域
- `agentStatus`: `'idle' | 'thinking' | 'executing' | 'error'`
- `sessionId`: 当前会话 ID
- `workflowState`: DAG 工作流状态

**3. PanelContext** — 面板 UI 领域
- `activeBottomTab`: `'terminal' | 'todo' | 'workflow'`
- `sidebarCollapsed`: boolean
- `chatCollapsed`: boolean
- `bottomPanelHeight`: number

### CopilotKit 集成策略

#### 版本决策：迁移到 v2 API

基于 CopilotKit MCP 文档调研，v2 迁移路径已明确：
- **前端包合并**：`@copilotkit/react-core` + `@copilotkit/react-ui` → 统一从 `@copilotkit/react-core/v2` 导入
- **样式变更**：`@copilotkit/react-ui/styles.css` → `@copilotkit/react-core/v2/styles.css`
- **后端不变**：`@copilotkit/runtime` 无需改动，`CopilotRuntime` + `HttpAgent` 配置保持原样
- **向后兼容**：v1 的 `useCopilotAction` / `useCopilotReadable` / `useCoAgent` 在 v2 中仍然可用

**决策**：在 Task 0 验证通过后，直接迁移到 v2 API，获得以下优势：
1. `useAgent` 替代 `useCoAgent` — 共享状态 + 时间旅行 + 多 Agent 执行
2. `useFrontendTool` 替代 `useCopilotAction` — 更好的类型安全（支持 Zod schema）
3. `useAgentContext` 替代 `useCopilotReadable` — 更清晰的语义
4. CopilotChat v2 Slot 系统 — 精细定制每个 UI 元素
5. `useCopilotChat` headless UI — 完全自定义聊天界面

#### 迁移步骤（在 Task 0 中执行）

```typescript
// 1. 更新样式导入 (layout.tsx)
// 旧: import "@copilotkit/react-ui/styles.css";
// 新: import "@copilotkit/react-core/v2/styles.css";

// 2. 更新组件导入 (page.tsx / ChatPanel.tsx)
// 旧: import { CopilotSidebar } from "@copilotkit/react-ui";
// 新: import { CopilotChat } from "@copilotkit/react-core/v2";

// 3. 更新 hook 导入 (useCopilotIntegration.ts)
// 旧: import { useCopilotAction, useCopilotReadable } from "@copilotkit/react-core";
// 新: import { useFrontendTool, useAgentContext } from "@copilotkit/react-core/v2";
//     // v1 hook 仍可用：import { useCopilotAction, useCopilotReadable } from "@copilotkit/react-core";
```

#### 集成四层

1. **useAgentContext（v2）/ useCopilotReadable（v1）** — 将编辑器状态、当前文件、工作区信息暴露给 AI
2. **useFrontendTool（v2）/ useCopilotAction（v1）** — 注册 `open_file`、`insert_code`、`run_command`、`update_todo` 等前端动作，支持 `render()` 自定义 UI
3. **CopilotChat（v2）** 替代 CopilotSidebar — 嵌入右侧面板，通过 Slot 系统精细定制
4. **useAgent / useCoAgent 共享状态** — 监听后端 Agent 状态变化，驱动 WorkflowPanel 更新
   - **主方案**：通过 `useAgent({ agentId: 'coding_agent' })` 获取 `agent.state`，监听 `STATE_DELTA` / `STATE_SNAPSHOT` 事件自动同步
   - **实现方式**：`agent.subscribe({ onStateChanged: (args) => updateWorkflowState(args.state) })`
   - **降级方案**：若后端 AG-UI 端点未发射 STATE_DELTA 事件，使用 `useCoAgentStateRender` 注册 workflow 状态渲染，或退化为 `useAgentStatus` 轮询

#### CopilotChat v2 Slot 系统

CopilotChat v2 提供 Slot 系统，支持四种定制方式：
1. **Tailwind 类名字符串** — 添加/覆盖 CSS 类
2. **Props 对象** — 传递额外属性给默认组件
3. **自定义组件** — 完全替换默认组件
4. **嵌套子 Slot** — 逐层深入定制子组件

```tsx
// 示例：定制 ChatPanel 中的 CopilotChat
<CopilotChat
  agentId="coding_agent"
  labels={{
    chatInputPlaceholder: "Ask mini-OpenCode...",
    welcomeMessageText: "Hi! I'm your AI coding assistant.",
  }}
  chatView={{
    // 定制消息视图
    assistantMessage: {
      // 隐藏不需要的按钮
      readAloudButton: () => null,
      regenerateButton: () => null,
      // 定制工具调用渲染
      toolCallsView: ({ toolCalls }) => <CustomToolCallList calls={toolCalls} />,
    },
    // 定制欢迎屏幕
    welcomeScreen: {
      className: "bg-surface-1",
    },
  }}
  onError={(event) => console.error('[CopilotChat]', event.error)}
/>
```

#### CopilotKit 主题集成

CopilotKit 内置 7 个 CSS 变量，需与项目色彩系统对齐：

```tsx
// 在 CopilotKit 外层 div 中覆盖 CopilotKit 主题变量
<div style={{
  "--copilot-kit-primary-color": "var(--color-primary)",       // #0ea5e9
  "--copilot-kit-contrast-color": "var(--color-text-inverse)",  // #0f172a
  "--copilot-kit-background-color": "var(--color-surface-1)",   // #0f172a
  "--copilot-kit-secondary-color": "var(--color-surface-2)",    // #1e293b
  "--copilot-kit-secondary-contrast-color": "var(--color-text-primary)", // #f1f5f9
  "--copilot-kit-separator-color": "var(--color-surface-3)",    // #334155
  "--copilot-kit-muted-color": "var(--color-text-muted)",       // #64748b
} as CopilotKitCSSProperties}>
  <CopilotChat ... />
</div>
```

也可通过 CSS 类名精细覆盖：
```css
.copilotKitMessages { font-family: var(--font-jetbrains-mono), monospace; }
.copilotKitInput { font-family: var(--font-dm-sans), sans-serif; }
.copilotKitAssistantMessage { background: var(--color-surface-2); }
.copilotKitUserMessage { background: rgba(14, 165, 233, 0.15); }
```

#### AG-UI 事件流（已验证可用）

AG-UI 协议定义了 25 种事件类型，与本项目相关的核心事件：

| 事件 | 用途 | 前端消费方式 |
|------|------|-------------|
| `STATE_SNAPSHOT` | 完整状态快照（初始同步） | `agent.subscribe({ onStateChanged })` |
| `STATE_DELTA` | 增量状态更新（JSON Patch RFC 6902） | `agent.subscribe({ onStateChanged })` |
| `MESSAGES_SNAPSHOT` | 完整对话历史 | CopilotChat 自动处理 |
| `TOOL_CALL_START/END` | 工具调用生命周期 | `useCopilotAction.render()` |
| `RUN_STARTED/FINISHED` | Agent 运行生命周期 | `agent.isRunning` |
| `STEP_STARTED/FINISHED` | Agent 步骤级进度 | `agent.subscribe({ onStepStartedEvent, onStepFinishedEvent })` |

前端通过 `agent.subscribe()` 注册订阅者，所有状态变更通过 `STATE_SNAPSHOT` + `STATE_DELTA` 自动同步到 `agent.state`。

### Monaco Editor 多标签策略

**单实例 + Model 切换**（非多实例）：

```typescript
// 每个打开的文件创建一个 model，切换标签时只切换 model
const model = monaco.editor.createModel(content, language, monaco.Uri.file(path));
editor.setModel(model);
```

优势：内存占用稳定在 ~8MB，切换零延迟，无需重复初始化。

### TerminalClient 单例化

通过 Context 共享单一 WebSocket 连接，避免多组件各自创建实例导致重连风暴：

```typescript
// TerminalContext 提供单一 client 实例
const TerminalContext = createContext<TerminalClient | null>(null);
// 在 layout 层创建一次，所有消费组件共享
```

### 键盘快捷键层

| 快捷键 | 功能 | 实现位置 |
|--------|------|----------|
| `Ctrl+S` | 保存当前文件 | EditorContext |
| `Ctrl+P` | 快速打开文件 | 全局 |
| `Ctrl+`` | 切换终端面板 | PanelContext |
| `Ctrl+B` | 切换侧边栏 | PanelContext |
| `Ctrl+Shift+P` | 命令面板（远期） | 全局 |

使用 `useEffect` + `keydown` 事件监听，在 `WorkspaceProvider` 统一注册。

---

## 任务分解

### Task 0: 基础设施验证与版本锁定

**目标**：在开始重构前确认技术栈兼容性，消除后续风险

**验证项**：
- 执行 CopilotKit v1→v2 迁移：更新 import 路径 + 样式导入，确认无编译错误
- 确认 `@copilotkit/react-core/v2` 的 `CopilotChat` + `useFrontendTool` + `useAgentContext` 在当前 Next.js 16 + React 19 下正常工作
- 确认 `useAgent({ agentId: 'coding_agent' })` 能通过 AG-UI 协议获取 agent.state 和订阅 STATE_DELTA 事件
- 确认 CopilotChat v2 Slot 系统可用（chatView prop 可传入自定义组件）
- 确认 Monaco Editor `@monaco-editor/react@4.7.x` 在 React 19 下无兼容问题
- 验证 `next.config.ts` 的 rewrites 规则能正确代理后端 API
- 运行 `npm run dev` 确认迁移后代码可正常启动

**产出**：v2 迁移验证报告 + AG-UI 事件流可用性确认 + 降级方案决策

**时长估计**：0.5 天

### Task 1: 状态管理 + 布局骨架 + 基础设施

**目标**：建立三 Context 分治状态、IDE 三栏布局骨架、错误边界和全局样式

**文件变更**：
- 新建 `src/contexts/EditorContext.tsx` — 编辑器领域状态
- 新建 `src/contexts/ChatContext.tsx` — AI 交互领域状态
- 新建 `src/contexts/PanelContext.tsx` — 面板 UI 领域状态
- 新建 `src/contexts/TerminalContext.tsx` — TerminalClient 单例
- 新建 `src/components/layout/Sidebar.tsx` — 左侧边栏骨架（占位）
- 新建 `src/components/layout/ResizablePanel.tsx` — 可拖拽调整高度的面板容器
- 新建 `src/components/common/ErrorBoundary.tsx` — 全局错误边界（**从 Task 5 前移**）
- 新建 `src/components/common/EmptyState.tsx` — 空状态占位符（**从 Task 5 前移**）
- 新建 `src/components/common/LoadingSpinner.tsx` — 加载指示器（**从 Task 5 前移**）
- 重写 `src/app/page.tsx` — 新的 IDE 布局
- 重写 `src/app/layout.tsx` — 包裹三个 Provider + TerminalProvider
- 重写 `src/app/globals.css` — 完整 Color Token 系统 + 字体修复 + 全局样式

**EditorContext 核心接口**：
```typescript
interface EditorState {
  activeFile: string | null;
  openFiles: FileTab[];          // { path: string; language: string; modified: boolean }
  fileContents: Map<string, string>;  // 内容缓存
  unsavedFiles: Set<string>;          // 未保存标记
}

type EditorAction =
  | { type: 'OPEN_FILE'; path: string; content: string; language: string }
  | { type: 'CLOSE_FILE'; path: string }
  | { type: 'SET_ACTIVE_FILE'; path: string }
  | { type: 'UPDATE_CONTENT'; path: string; content: string }
  | { type: 'SAVE_FILE'; path: string };
```

**ChatContext 核心接口**：
```typescript
interface ChatState {
  agentStatus: 'idle' | 'thinking' | 'executing' | 'error';
  sessionId: string | null;
  workflowState: WorkflowState | null;
}
```

**PanelContext 核心接口**：
```typescript
interface PanelState {
  activeBottomTab: 'terminal' | 'todo' | 'workflow';
  sidebarCollapsed: boolean;
  chatCollapsed: boolean;
  bottomPanelHeight: number;     // 150-600px, 默认 280
}
```

**ResizablePanel 实现要点**：
- 拖拽手柄：4px 高度，hover 时变亮 + cursor: row-resize
- 实时预览：拖拽过程中直接改变高度
- 吸附点：150px / 280px / 450px（距吸附点 ±20px 自动吸附）
- 双击手柄：重置为默认 280px

**globals.css 关键修复**：
```css
/* 删除 font-family: Arial 行 */
/* 应用字体变量 */
body {
  font-family: var(--font-dm-sans), sans-serif;
  background: var(--color-surface-0);
  color: var(--color-text-primary);
}
```

### Task 2: CopilotKit 集成增强与自定义聊天面板

**目标**：用 CopilotChat 替代 CopilotSidebar，集成 useCopilotReadable 和 useCopilotAction，实现 AI → UI 的双向联动

**文件变更**：
- 新建 `src/components/chat/ChatPanel.tsx` — 基于 CopilotChat 的右侧聊天面板，包含 Agent 选择器和自定义消息渲染
- 新建 `src/hooks/useCopilotIntegration.ts` — 集中管理 CopilotKit 集成（useCopilotReadable 共享状态 + useCopilotAction 注册动作）
- 更新 `src/hooks/useFiles.ts` — 完善：handler 执行后 dispatch 到 EditorContext（而非仅 setState）
- 重写 `src/hooks/useTerminal.ts` — 连接 TerminalContext 单例，实现真实的命令执行
- 更新 `src/app/api/copilotkit/route.ts` — 保持不变（后端 @copilotkit/runtime 无需改动）

**CopilotKit v2 集成要点**：
```typescript
// useAgentContext (v2) / useCopilotReadable (v1) - 向 AI 共享上下文
import { useAgentContext } from "@copilotkit/react-core/v2";
useAgentContext({
  description: "Current workspace state",
  value: { activeFile, openFiles, agentStatus }
});

// useFrontendTool (v2) / useCopilotAction (v1) - 注册 UI 操作
import { useFrontendTool } from "@copilotkit/react-core/v2";
import { z } from "zod";
useFrontendTool({
  name: "open_file",
  description: "Open a file in the editor",
  parameters: z.object({
    path: z.string().describe("Absolute path to the file"),
  }),
  handler: async ({ path }) => {
    const result = await readFile(path);
    if (result.data) {
      editorDispatch({ type: 'OPEN_FILE', path, content: result.data.content, language: detectLang(path) });
    }
  },
  // v2 支持自定义渲染（与 v1 useCopilotAction.render 一致）
});

// useAgent (v2) - 获取 Agent 共享状态
import { useAgent } from "@copilotkit/react-core/v2";
const { agent } = useAgent({ agentId: 'coding_agent' });
// agent.state - Agent 当前状态（自动同步 STATE_SNAPSHOT + STATE_DELTA）
// agent.isRunning - Agent 是否正在运行
// agent.subscribe({ onStateChanged, onStepStartedEvent, ... }) - 事件订阅
```

**useFiles.ts 修复关键**：当前 handler 返回值无消费者。修复为直接 dispatch 到 EditorContext：
```typescript
// 修复前：handler 内部 setState，结果无人使用
// 修复后：handler 内部 dispatch 到 Context，所有消费者自动更新
handler: async ({ path }) => {
  const result = await readFile(path);
  if (result.data) {
    editorDispatch({ type: 'OPEN_FILE', path, content: result.data.content, language: detectLang(path) });
  }
  return result.data?.content || result.error || 'Failed to read file';
}
```

**useTerminal.ts 修复关键**：当前是纯存根。修复为调用 TerminalContext 的真实 client：
```typescript
handler: async ({ command }) => {
  const client = useContext(TerminalContext);
  // 返回 Promise，等待命令执行完成
  return new Promise((resolve) => {
    const handler = (msg: TerminalMessage) => {
      if (msg.type === 'output') resolve(msg.stdout || msg.stderr);
    };
    client.execute(command);
  });
}
```

### Task 3: 编辑器组件增强与文件树

**目标**：CodeEditor 支持多文件标签页 + Model 切换；Sidebar 显示可交互文件树

**文件变更**：
- 重写 `src/components/editor/CodeEditor.tsx` — 多标签页、单 Monaco 实例 + Model 切换、自动保存、语言检测、与 EditorContext 联动
- 新建 `src/components/layout/FileTree.tsx` — 从 `/api/files/tree` 加载目录树，支持点击/双击打开文件、目录展开折叠
- 新建 `src/components/editor/EditorTabs.tsx` — 标签页栏（从 CodeEditor 拆出）
- 更新 `src/components/layout/Sidebar.tsx` — 集成 FileTree + 会话列表
- 更新 `src/lib/api.ts` — 无变更（类型已完备）

**CodeEditor 多标签核心实现**：
```typescript
// 单 Monaco 实例 + model 切换
const editorRef = useRef<monaco.editor.IStandaloneCodeEditor | null>(null);
const modelsRef = useRef<Map<string, monaco.editor.ITextModel>>(new Map());

// 打开文件时创建或复用 model
const getOrCreateModel = (path: string, content: string, language: string) => {
  const uri = monaco.Uri.file(path);
  let model = monaco.editor.getModel(uri);
  if (!model) {
    model = monaco.editor.createModel(content, language, uri);
  }
  return model;
};

// 切换标签 = 切换 model
useEffect(() => {
  if (activeFile && editorRef.current) {
    const model = getOrCreateModel(activeFile, content, language);
    editorRef.current.setModel(model);
  }
}, [activeFile]);
```

**FileTree 实现要点**：
- 初始加载：`getFileTree(projectRoot, 2)` — 仅前2层深度
- 懒展开：点击目录时 `listDirectory(path)` 加载子项
- 大项目保护：超过 500 个子项时显示 "...more items"
- 图标：使用 lucide-react 的 File/ Folder/ ChevronRight
- 点击文件：dispatch `OPEN_FILE` 到 EditorContext

**语言检测**：
```typescript
const EXT_LANG_MAP: Record<string, string> = {
  '.py': 'python', '.ts': 'typescript', '.tsx': 'typescript',
  '.js': 'javascript', '.json': 'json', '.yaml': 'yaml',
  '.md': 'markdown', '.css': 'css', '.html': 'html',
};
function detectLang(path: string): string {
  const ext = path.substring(path.lastIndexOf('.'));
  return EXT_LANG_MAP[ext] || 'plaintext';
}
```

### Task 4: 底部面板功能完善（Terminal + Todo + Workflow）

**目标**：实现 Tab 切换、连接所有面板到后端数据源

**文件变更**：
- 新建 `src/components/layout/BottomPanel.tsx` — Tab 切换容器 + 拖拽调整高度 + ResizablePanel
- 更新 `src/components/terminal/TerminalView.tsx` — 从 TerminalContext 获取共享 client（而非自建实例）
- 重写 `src/components/todo/TodoPanel.tsx` — 注册 `useCopilotAction('update_todo')` + 本地 state 管理
- 重写 `src/components/workflow/WorkflowPanel.tsx` — 从 ChatContext 读取 workflowState
- 更新 `src/hooks/useAgent.ts` — 从 ChatContext 读取 agentStatus（不再独立轮询）

**TerminalView 修复**：改为消费 TerminalContext 单例
```typescript
// 修复前：组件内部 new TerminalClient()，多个实例可能重连风暴
// 修复后：useContext(TerminalContext) 共享单一连接
const client = useContext(TerminalContext);
```

**TodoPanel 真实实现**：
```typescript
// 通过 CopilotAction 注册 update_todo，Agent 可调用
useCopilotAction({
  name: "update_todo",
  description: "Update the task list",
  parameters: [
    { name: "todos", type: "object[]", description: "List of {id, content, status}" },
  ],
  handler: async ({ todos }) => {
    setTodos(todos.map(t => ({ ...t, status: t.status || 'pending' })));
  },
});
```

**WorkflowPanel 真实实现**：
```typescript
// 方案A（主方案）：通过 useAgent 订阅 AG-UI 事件
import { useAgent } from "@copilotkit/react-core/v2";
const { agent } = useAgent({ agentId: 'workflow_agent' });

// 订阅状态变更事件（STATE_SNAPSHOT + STATE_DELTA）
useEffect(() => {
  if (!agent) return;
  const subscription = agent.subscribe({
    onStateChanged: ({ state }) => {
      // state 包含 workflow 阶段、subtask 列表、迭代次数等
      chatDispatch({ type: 'UPDATE_WORKFLOW_STATE', payload: state });
    },
    onStepStartedEvent: ({ event }) => {
      // event.stepName 对应 workflow 的 Plan/Code/Test/Fix 阶段
      chatDispatch({ type: 'SET_AGENT_STATUS', status: 'executing' });
    },
    onStepFinishedEvent: ({ event }) => {
      chatDispatch({ type: 'SET_AGENT_STATUS', status: 'thinking' });
    },
  });
  return () => subscription.unsubscribe();
}, [agent]);

// 方案B（降级）：使用 useCoAgentStateRender 渲染中间状态
import { useCoAgentStateRender } from "@copilotkit/react-core";
useCoAgentStateRender({
  name: "workflow_agent",
  render: ({ status, state }) => <WorkflowPanelView state={state} status={status} />,
});

// 方案C（最简降级）：使用 CopilotAction 注册 workflow_update
useCopilotAction({
  name: "workflow_update",
  description: "Update workflow progress",
  parameters: [{ name: "state", type: "object" }],
  handler: async ({ state }) => chatDispatch({ type: 'UPDATE_WORKFLOW_STATE', payload: state }),
});
```

### Task 5: 视觉精炼与交互打磨

**目标**：将工业终端美学贯穿到每个细节，补齐缺失的 UI 原子组件

**文件变更**：
- 新建 `src/components/ui/Button.tsx` — 主交互按钮（primary/ghost/danger 变体）
- 新建 `src/components/ui/Badge.tsx` — 状态标签（带颜色语义）
- 新建 `src/components/ui/Tooltip.tsx` — 轻量提示（纯 CSS 实现，无额外依赖）
- 新建 `src/components/layout/Header.tsx` — 顶部栏（Agent 呼吸灯状态指示器 + 会话下拉 + 快捷键提示）
- 更新 `src/app/globals.css` — 补充动画 keyframes（呼吸灯、淡入、滑入）
- 更新各组件的 className — 应用设计系统的 color token + 动效

**Header 组件详细设计**：
```
+--------------------------------------------------------------------+
| ◉ mini-OpenCode  │  🟢 Agent: Idle  │  Session: abc123  │  ⌨️ ⌘P ⌘B  |
| ══════════════════════════════════════════════════════════════════ |
+--------------------------------------------------------------------+
  ◉ = Logo (primary色)    🟢 = 呼吸灯状态    ═ = 1px primary 品牌线
```

**Agent 呼吸灯动画**：
```css
@keyframes breathe {
  0%, 100% { opacity: 0.4; transform: scale(1); }
  50% { opacity: 1; transform: scale(1.2); }
}
.agent-status--thinking .status-dot {
  animation: breathe 2s ease-in-out infinite;
  background: var(--color-accent);
}
.agent-status--executing .status-dot {
  animation: breathe 1.2s ease-in-out infinite;
  background: var(--color-primary);
}
```

**组件级视觉打磨清单**：
- TabButton：活跃态加 `shadow: var(--shadow-glow)` 底部光晕
- Sidebar 项：hover 态左侧 2px primary 色指示线
- CodeEditor 标签：关闭按钮从 "x" 改为 × 圆形按钮 + hover 变亮
- TodoPanel 状态：从文字字符（"v"/"..."/"o"）改为 SVG 图标 ✓ / ⟳ / ○
- TerminalView：输入框 focus 态加 `shadow: var(--shadow-glow)`
- WorkflowPanel 进度条：从 `->` 改为带动画的 chevron 连线

### Task 6: 验证与集成测试

**目标**：确保所有组件正确渲染、后端兼容性完好、视觉品质达标

**功能验证项**：
- `npm run dev` 启动无编译错误
- CopilotKit 连接后端 AG-UI 端点正常
- Tab 切换功能正常（Terminal / Todo / Workflow）
- 文件树加载和文件打开功能正常
- 终端 WebSocket 连接正常（通过 TerminalContext 单例）
- 响应式布局在不同窗口大小下正确
- AI 调用 `open_file` action 后编辑器正确更新
- 键盘快捷键 `Ctrl+B` / `Ctrl+`` / `Ctrl+S` 工作正常

**视觉验证项**：
- 字体渲染正确（DM Sans + JetBrains Mono，非 Arial）
- 颜色 token 一致性（无硬编码颜色值）
- 呼吸灯动画流畅
- 面板拖拽手感自然，吸附点工作正常
- 暗色主题下文字对比度 >= 4.5:1（WCAG AA）

**降级验证**：
- 后端未启动时：ErrorBoundary 捕获、EmptyState 提示、TerminalView 显示重连
- AG-UI 事件不可用时：WorkflowPanel 退化为 useCoAgentStateRender 或 CopilotAction 驱动

---

## 关键设计决策

1. **三 Context 分治**：避免 WorkspaceContext 膨胀为 God Object，按领域拆分 Editor/Chat/Panel
2. **CopilotChat 替代 CopilotSidebar**：获得更多自定义能力，支持自定义消息渲染和 Agent 选择器
3. **CSS 变量系统**：完整的 Color Token + Spacing + Motion 体系，便于后续亮色/暗色主题切换
4. **不引入新的重量级依赖**：复用现有 Tailwind CSS 4 + lucide-react 图标，面板拖拽用原生实现
5. **Monaco 单实例 + Model 切换**：控制内存 ~8MB，切换零延迟
6. **TerminalClient 单例**：避免多组件各自创建 WS 连接导致重连风暴
7. **v2 API 迁移**：基于 MCP 文档调研确认迁移路径清晰（仅改 import 路径，后端不变），v2 提供更强制类型安全、Slot 系统和 useAgent 共享状态
8. **AG-UI 事件流已验证**：STATE_SNAPSHOT + STATE_DELTA（JSON Patch RFC 6902）已确认可用，通过 agent.subscribe() 消费；降级策略保留为后备
9. **CopilotKit 主题集成**：通过 CopilotKitCSSProperties 将 7 个 CopilotKit CSS 变量映射到项目色彩系统，确保 UI 一致性
9. **错误边界前移**：重构期间最易出白屏，ErrorBoundary 从 Task 5 前移到 Task 1

## 依赖关系

```
Task 0 (基础设施验证) ──> Task 1 (状态+布局+基础设施)
                            │
              ┌─────────────┼─────────────┐
              ▼             ▼             ▼
         Task 2        Task 3        Task 4
      (CopilotKit)   (编辑器+       (底部面板)
        集成)        文件树)
              │             │             │
              └──────┬──────┘─────────────┘
                     ▼
              Task 5 (视觉精炼)
                     │
                     ▼
              Task 6 (验证测试)
```

Task 0 是前提，验证通过后进入 Task 1。
Task 1 是骨架，完成后 Task 2/3/4 可并行推进。
Task 5 在功能就绪后进行视觉打磨。
Task 6 最终验证。

## 风险与缓解

| 风险 | 概率 | 影响 | 缓解措施 |
|------|------|------|----------|
| CopilotKit v1→v2 迁移风险 | 中 | 中 | Task 0 验证迁移路径，v1 hook 在 v2 中仍可用作为后备 |
| AG-UI 后端未发射 STATE_DELTA | 中 | 中 | 使用 useCoAgentStateRender 降级，或 CopilotAction 注册 workflow_update |
| Monaco 多标签内存溢出 | 中 | 中 | 单实例 + Model 切换策略 |
| PanelContext 膨胀 | 中 | 中 | 已拆分为三 Context |
| 文件树大项目卡顿 | 中 | 中 | 懒加载 + 500项截断 |
| 重构期间功能断裂 | 中 | 高 | 渐进式迁移，每次提交可运行 |
| Geist 字体被 Arial 覆盖 | 高 | 低 | globals.css 修复（Task 1） |
