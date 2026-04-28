# 2026年4月21日 项目进度

## 今日工作总结

### 1. File Explorer 路径错误修复

**问题描述**：
- 左侧文件浏览器（File Explorer）显示错误：`{"detail":"Path must be absolute"}`
- 前端使用相对路径 `"."` 调用 `listDirectory`，后端 API 要求绝对路径

**解决方案**：
- ✅ 后端新增 `GET /api/project-root` 端点，返回项目根目录绝对路径
- ✅ 前端 `api.ts` 添加 `getProjectRoot()` 函数
- ✅ `FileTree.tsx` 组件修改为先获取项目根目录，再使用绝对路径加载文件树
- ✅ 修复 TypeScript 类型错误（`string | null` 类型收窄问题）

**修改文件**：
- `src/mini_opencode/server/api/router.py` - 添加 `/api/project-root` GET 端点
- `frontend/src/lib/api.ts` - 添加 `ProjectRootResponse` 类型和 `getProjectRoot()` 函数
- `frontend/src/components/layout/FileTree.tsx` - 使用绝对路径加载文件树

---

### 2. 项目根目录统一管理改造

**问题描述**：
- API 层从环境变量 `PROJECT_ROOT` 或 `os.getcwd()` 获取项目目录
- Agent 层通过 `project.py` 模块级别初始化，默认为 `Path.cwd()`
- 导致 API 和 Agent 使用不同的目录源，造成混乱

**核心改造**：

#### 2.1 重构 `project.py` - 集中管理项目根目录
- ✅ 支持从环境变量 `PROJECT_ROOT` 自动初始化
- ✅ 添加 `set_root_dir()` 方法用于动态更改目录
- ✅ 使用懒加载单例模式，确保全局一致性
- ✅ 保持向后兼容性

**修改文件**：
- `src/mini_opencode/project.py` - 实现 `Project` 类，添加 `set_root_dir()` 方法

#### 2.2 统一所有 Agent 初始化方式
- ✅ 移除 `coding_agent.py` 中手动设置 `project.root_dir` 的代码
- ✅ 移除 `workflow.py` 中手动设置 `project.root_dir` 的代码
- ✅ 移除 `subagents_workflow.py` 中手动设置 `project.root_dir` 的代码
- ✅ 所有 Agent 现在都依赖 `project` 模块的自动初始化机制

**修改文件**：
- `src/mini_opencode/agents/coding_agent.py`
- `src/mini_opencode/agents/workflow.py`
- `src/mini_opencode/agents/subagents_workflow.py`

#### 2.3 API 层增强
- ✅ `GET /api/project-root` - 获取当前项目根目录
- ✅ `POST /api/project-root` - 动态设置项目根目录（带路径验证）

**修改文件**：
- `src/mini_opencode/server/api/router.py` - 添加 POST 端点

#### 2.4 前端 API 客户端更新
- ✅ 添加 `getProjectRoot()` - 获取项目根目录
- ✅ 添加 `setProjectRoot(path)` - 设置项目根目录

**修改文件**：
- `frontend/src/lib/api.ts` - 添加 `SetProjectRootResponse` 类型和 `setProjectRoot()` 函数

---

### 3. 环境变量加载时机修复

**问题描述**：
- 虽然在 `.env` 文件中设置了 `PROJECT_ROOT=D:\python\code\minicode_test`
- 但前端显示的还是 mini-OpenCode 项目本身的目录
- 调试发现环境变量确实已加载，但文件树内容不对

**根本原因**：
- `project.py` 在模块级别（第 99 行）执行 `project = get_project()`
- 此时 `.env` 文件还没有被 `load_dotenv()` 加载
- `os.getenv('PROJECT_ROOT')` 返回 `None`，使用 `Path.cwd()` 作为默认值

**解决方案**：
- ✅ 在 `project.py` 开头添加 `load_dotenv()` 调用
- ✅ 确保在读取 `PROJECT_ROOT` 环境变量之前，`.env` 文件已经被加载

**修改文件**：
- `src/mini_opencode/project.py` - 在模块顶部添加 `from dotenv import load_dotenv` 和 `load_dotenv()` 调用

**验证结果**：
- ✅ 后端调试日志显示：`PROJECT_ROOT = D:\python\code\minicode_test`
- ✅ 前端 Console 显示：`Project root: D:\python\code\minicode_test`
- ✅ 文件树正确显示 minicode_test 项目的内容（configs/, examples/, scripts/, src/, tests/ 等）

---

### 4. 调试信息清理

**工作内容**：
- ✅ 移除 `project.py` 中的调试打印
- ✅ 移除 `main.py` 中的调试打印
- ✅ 移除 `files.py` 中的 3 处调试打印
- ✅ 移除 `FileTree.tsx` 中的 8 处 console.log

**修改文件**：
- `src/mini_opencode/project.py`
- `src/mini_opencode/server/main.py`
- `src/mini_opencode/server/api/files.py`
- `frontend/src/components/layout/FileTree.tsx`

---

### 5. Coding Agent Web 前端显示优化

**问题描述**：
- 前端只显示连续的文字回复，缺乏结构化的消息展示
- 调用工具时，前端不展示工具调用组件（bash、read、write、tree 等）
- 终端命令执行时，终端组件不显示任何命令操作和输出
- Markdown 格式化显示混乱

**核心改造**：

#### 5.1 后端 AG-UI 协议增强
- ✅ 添加 `ToolCallResultEvent` 事件发射（当 ToolMessage 接收时）
- ✅ 添加工具执行状态事件 `StateSnapshotEvent`（ToolCallStart 时发射）
- ✅ `StateDeltaEvent` 增加 `toolName` 字段
- ✅ 完善 AG-UI 协议完整事件流：Start → Args → End → Result

**修改文件**：
- `src/mini_opencode/server/api/agui.py` - 添加 ToolCallResultEvent 和 StateSnapshotEvent

#### 5.2 前端工具渲染器系统
- ✅ 创建 `useToolRenderers` hook，使用 CopilotKit v2 的 `useFrontendTool` API
- ✅ 实现 10 个工具渲染器：bash、read、write、edit、grep、ls、tree、web_search、web_crawl、todo_write
- ✅ 每个渲染器包含：工具名称徽章、状态指示器、参数显示、结果展示
- ✅ 工具状态使用 `ToolCallStatus` 枚举（InProgress/Executing/Complete）

**新增文件**：
- `frontend/src/hooks/useToolRenderers.tsx` - 工具渲染器 hook（670 行）

#### 5.3 Bash 工具终端转发
- ✅ bash 工具渲染器的 handler 将命令转发到终端 WebSocket
- ✅ 自动切换到终端面板显示命令输出
- ✅ 解决 Agent 内部执行 bash 时终端不显示的问题

**实现位置**：
- `frontend/src/hooks/useToolRenderers.tsx` - bash 工具 handler

#### 5.4 注册工具渲染器到页面
- ✅ 在 `page.tsx` 中调用 `useToolRenderers()` hook
- ✅ 创建 `AgentStatusTracker` 组件并添加到页面

**修改文件**：
- `frontend/src/app/page.tsx` - 添加工具渲染器和状态追踪器

#### 5.5 Markdown CSS 样式修复
- ✅ 针对 CopilotKit v2 的 assistant 消息添加专门样式
- ✅ 修复代码块、行内代码、标题、列表、链接、引用、表格等元素样式
- ✅ 添加工具状态脉冲动画（`@keyframes pulse`）
- ✅ 支持亮色/暗色主题适配

**修改文件**：
- `frontend/src/app/globals.css` - 添加 ~110 行 Markdown 样式修复

#### 5.6 Agent 状态追踪
- ✅ 创建 `useAgentStatusTracker` hook 同步 CopilotKit Agent 事件到 ChatContext
- ✅ 监听 onRunStartedEvent → "thinking"
- ✅ 监听 onToolCallStartEvent → "executing"
- ✅ 监听 onRunFinishedEvent → "idle"
- ✅ 监听 onRunErrorEvent → "error"

**新增文件**：
- `frontend/src/hooks/useAgentStatusTracker.ts` - Agent 状态追踪器

**验证结果**：
- ✅ 前端 `next build` 编译成功（无 TypeScript 错误）
- ✅ 后端 Python 导入验证通过（`from mini_opencode.server.api.agui import agui_router`）
- ✅ 5 个 AG-UI API 测试全部通过
- ✅ 工具调用完整事件流已建立

---

### 6. 跨平台终端支持改造

**问题描述**：
- 原有 `BashTerminal` 类使用 `pexpect.spawn("/bin/bash")`，在 Windows 上无法运行
- 终端工具硬编码 Unix/Linux 命令，Windows 环境无法执行 Agent 生成的命令
- 测试文件在 Windows 上被跳过，无法验证终端功能
- Agent 在 Windows 环境下完全无法执行任何 shell 命令

**核心改造**：

#### 6.1 修复 BashTerminal 析构函数 Bug
- ✅ 修复 `__del__` 方法中的 `AttributeError`
- ✅ 添加 `hasattr(self, 'shell')` 检查，防止初始化失败时崩溃
- ✅ 保证对象在任何状态下都能安全销毁

**修改文件**：
- `src/mini_opencode/tools/terminal/bash_terminal.py` - 修复 `close()` 方法

#### 6.2 创建跨平台 Terminal 类
- ✅ 新建 `CrossPlatformTerminal` 类，使用 `subprocess` 替代 `pexpect`
- ✅ 平台自动检测：Windows 使用 PowerShell，Linux/Mac 使用 Bash
- ✅ Windows 使用列表格式：`subprocess.run([shell, "-Command", command])`
- ✅ Unix 使用字符串格式：`subprocess.run(command, shell=True, executable="/bin/bash")`
- ✅ 零额外依赖，仅使用 Python 标准库

**新增文件**：
- `src/mini_opencode/tools/terminal/terminal.py` - 跨平台 Terminal 类（250+ 行）

#### 6.3 修改 bash.py 支持平台自适应
- ✅ 导入 `CrossPlatformTerminal` 替代原有 `BashTerminal`
- ✅ 自动根据平台选择合适的 Shell（Windows: PowerShell, Linux/Mac: Bash）
- ✅ 添加 Windows PowerShell 命令白名单：
  - 文件操作：`Get-ChildItem`, `New-Item`, `Remove-Item`, `Copy-Item`, `Move-Item`
  - 内容查看：`Get-Content`, `Select-String`, `Measure-Object`
  - 系统命令：`Get-Location`, `Set-Location`, `Test-Path`, `Write-Output`
  - 开发工具：`python`, `pip`, `uv`, `git`, `node`, `npm`
- ✅ 保留 Unix/Linux 命令白名单作为向后兼容
- ✅ 添加危险命令检测（`rm -rf /`, `del /f` 等）

**修改文件**：
- `src/mini_opencode/tools/terminal/bash.py` - 平台自适应改造（重写 60% 代码）
- `src/mini_opencode/tools/terminal/__init__.py` - 导出 `CrossPlatformTerminal`

#### 6.4 编写完整测试套件
- ✅ 创建 `test_terminal.py` - 29 个单元测试
  - 初始化测试（5 个）：默认目录、自定义目录、平台检测
  - 命令执行测试（6 个）：简单命令、带参数、超时处理
  - 错误处理测试（3 个）：超时异常、返回码错误、命令不存在
  - 工作目录测试（2 个）：获取目录、切换目录
  - 清理和资源管理测试（5 个）：上下文管理器、多次关闭
  - 跨平台测试（8 个）：Windows/Unix 格式差异、命令白名单

- ✅ 创建 `test_terminal_integration.py` - 集成测试
  - 实际命令执行验证
  - PowerShell 命令测试（Windows）
  - Bash 命令测试（Linux/Mac）

- ✅ 更新 `test_bash_terminal.py` - 添加平台跳过标记
  - Windows 上自动跳过（因为 pexpect 不可用）
  - Linux/Mac 上正常执行

**新增文件**：
- `tests/test_terminal.py` - CrossPlatformTerminal 单元测试（350 行）
- `tests/test_terminal_integration.py` - 集成测试（80 行）

**修改文件**：
- `tests/test_bash_terminal.py` - 添加 `pytestmark` 平台跳过标记

#### 6.5 测试结果验证
- ✅ 29/29 单元测试全部通过
- ✅ 集成测试通过
- ✅ Windows PowerShell 命令执行验证成功：
  ```powershell
  Write-Output "Hello from PowerShell"  # ✅ 成功
  Get-Location                           # ✅ 成功
  python --version                       # ✅ 成功（Python 3.12.7）
  ```
- ✅ 跨平台命令格式差异测试通过

**验证结果**：
- ✅ Windows 环境现在可以正常执行 PowerShell 命令
- ✅ Agent 生成的命令可以在 Windows 上正常运行
- ✅ 测试覆盖所有关键路径和边缘情况
- ✅ 向后兼容，保留原有 `BashTerminal` 类

---

## 技术要点

### subprocess 跨平台命令执行
- Windows 上使用 `shell=True` 时默认调用 `cmd.exe`，而非 PowerShell
- 必须使用列表格式：`subprocess.run(["powershell", "-Command", command])`
- Unix 上使用字符串格式 + `executable` 参数：`subprocess.run(command, shell=True, executable="/bin/bash")`
- 不同平台的命令格式和参数传递方式完全不同，需要分别处理

### pexpect 的跨平台限制
- `pexpect` 是 Unix 专用库，依赖伪终端（PTY）
- Windows 没有 PTY 概念，`pexpect.spawn` 直接不可用
- 使用 `subprocess` 是更好的跨平台方案，无需额外依赖

### 命令白名单设计
- Windows PowerShell 使用动词-名词格式（如 `Get-ChildItem`）
- Linux/Mac 使用传统 Unix 命令（如 `ls`, `cat`, `grep`）
- 需要根据平台动态切换白名单，避免误拦截合法命令
- 危险命令检测需要覆盖两个平台的破坏性命令

### Python 模块加载顺序问题
- 模块级别的代码在首次导入时立即执行
- `load_dotenv()` 必须在读取环境变量之前调用
- 解决方案：在依赖环境变量的模块中显式调用 `load_dotenv()`

### TypeScript 类型收窄
- 在异步函数中，TypeScript 无法识别 `if (!projectRoot) return;` 的类型收窄
- 解决方案：在类型检查后，将值赋值给常量 `const currentRoot = projectRoot`
- 在闭包中使用常量，TypeScript 可以正确推断类型

### 懒加载单例模式
- `project.py` 使用模块级别的单例 `project = get_project()`
- 通过 `set_root_dir()` 方法支持动态更新
- 确保全局只有一个项目根目录实例

### CopilotKit v2 ToolCallResultEvent 事件
- AG-UI 协议必须发射完整的工具调用事件流：Start → Args → End → Result
- `ToolCallResultEvent` 是 CopilotKit v2 渲染工具调用的关键事件
- 缺少 Result 事件会导致 `useRenderToolCall` 无法正确渲染工具状态

### React Hooks 规则
- Hooks 必须在组件顶层无条件调用，不能在 try/catch 中调用
- 解决方案：导出工厂函数返回组件，在组件内部调用 Hooks
- `useAgentStatusTracker()` 返回 `AgentStatusInner` 组件，由父组件在 ErrorBoundary 中渲染

### 文件扩展名问题
- `.ts` 文件不能包含 JSX 语法，TypeScript 编译器会报错
- 包含 JSX 的文件必须使用 `.tsx` 扩展名
- `useToolRenderers` 初始创建为 `.ts` 导致编译错误，后改为 `.tsx`

---

## 使用方式

### 方式 1：环境变量（推荐）
```bash
# 在 .env 文件中
PROJECT_ROOT=/path/to/your/project

# 或在启动时设置
export PROJECT_ROOT="/path/to/your/project"
make api
```

### 方式 2：动态 API 调用
```bash
# 设置新的项目根目录
curl -X POST http://localhost:8000/api/project-root \
  -H "Content-Type: application/json" \
  -d '{"path": "/path/to/new/project"}'
```

### 方式 3：前端集成
```typescript
import { setProjectRoot } from "@/lib/api";

// 动态切换项目目录
const result = await setProjectRoot("/new/project/path");
```

---

## 解决的问题

1. ✅ **目录一致性** - API 和 Agent 现在使用相同的项目根目录源
2. ✅ **用户可配置** - 支持通过环境变量或 API 动态设置操作目录
3. ✅ **路径安全** - 所有文件操作都基于统一的项目根目录进行验证
4. ✅ **全局同步** - 修改项目根目录后，所有组件自动同步
5. ✅ **工具调用可视化** - 前端现在可以正确显示所有工具调用过程
6. ✅ **终端输出显示** - Agent 执行的 bash 命令可以在终端组件中显示
7. ✅ **Markdown 渲染** - 消息内容的 Markdown 格式现在正确显示
8. ✅ **Agent 状态追踪** - 顶部状态栏可以实时反映 Agent 执行状态
9. ✅ **Windows 终端支持** - Agent 现在可以在 Windows 上执行 PowerShell 命令
10. ✅ **跨平台兼容** - 终端工具支持 Windows/Linux/Mac，零额外依赖
11. ✅ **析构安全** - BashTerminal 在任何状态下都能安全销毁

---

## 后续优化建议

### 项目根目录管理
1. 在前端添加项目根目录设置界面（UI 组件）
2. 添加项目切换历史记录功能
3. 支持多项目管理（保存多个项目路径配置）
4. 添加项目根目录变更的权限验证
5. 完善错误提示和用户引导

### Coding Agent 前端显示
1. 为工具渲染器添加更多视觉反馈（进度条、时间显示）
2. 支持工具调用的折叠/展开交互
3. 添加工具调用历史查看功能
4. 优化终端面板的自动滚动行为
5. 添加工具调用统计面板（调用次数、耗时等）
6. 支持自定义工具渲染器主题样式

### 跨平台终端支持
1. 支持用户自定义 Shell（如 zsh、cmd.exe、pwsh 等）
2. 添加命令执行历史记录功能
3. 支持命令执行超时动态调整
4. 添加更多平台特定命令白名单（如 macOS 的 `brew`）
5. 实现命令执行缓存机制（相同命令不重复执行）
6. 添加命令执行性能监控（耗时、内存占用）

---

## 相关文件

### 后端
- `src/mini_opencode/project.py` - 项目根目录集中管理
- `src/mini_opencode/server/api/router.py` - 项目根目录 API 端点
- `src/mini_opencode/server/api/files.py` - 文件操作 API
- `src/mini_opencode/server/api/agui.py` - AG-UI 协议端点
- `src/mini_opencode/agents/coding_agent.py` - 编码 Agent
- `src/mini_opencode/agents/workflow.py` - 工作流
- `src/mini_opencode/agents/subagents_workflow.py` - 多 Agent 工作流
- `src/mini_opencode/tools/terminal/terminal.py` - 跨平台 Terminal 类（新增）
- `src/mini_opencode/tools/terminal/bash.py` - 平台自适应 Bash 工具
- `src/mini_opencode/tools/terminal/bash_terminal.py` - BashTerminal 类（向后兼容）
- `src/mini_opencode/tools/terminal/__init__.py` - 模块导出

### 前端
- `frontend/src/lib/api.ts` - API 客户端
- `frontend/src/components/layout/FileTree.tsx` - 文件树组件
- `frontend/src/hooks/useToolRenderers.tsx` - 工具渲染器 hook（新增）
- `frontend/src/hooks/useAgentStatusTracker.ts` - Agent 状态追踪器（新增）
- `frontend/src/app/page.tsx` - 主页面
- `frontend/src/app/globals.css` - 全局样式

### 测试
- `tests/test_terminal.py` - CrossPlatformTerminal 单元测试（新增）
- `tests/test_terminal_integration.py` - 终端集成测试（新增）
- `tests/test_bash_terminal.py` - BashTerminal 单元测试（更新）

### 文档
- `docs/project_root_management.md` - 项目根目录管理详细文档（已创建）

---

**完成时间**：2026年4月21日
**状态**：✅ 已完成并验证