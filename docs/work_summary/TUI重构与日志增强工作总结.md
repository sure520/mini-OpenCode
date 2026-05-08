# mini-OpenCode TUI 重构与日志增强工作总结

> 会话日期：2026-05-07 ~ 2026-05-08
> 涉及范围：TUI 界面重构（Toad 风格）、流式显示修复、工具调用 UI 优化、结构化日志增强

---

## 一、TUI 界面 Toad-Style 重构

### 1.1 背景

原有 TUI 界面布局混乱，输入框无法输入文字、F2 设置界面崩溃、组件垂直堆叠而非水平排列等问题频发，需要参考 [Toad](https://github.com/batrachianai/toad) 项目的单列对话流设计进行重构。

### 1.2 重构内容

| 组件 | 改动 |
|---|---|
| `toad_prompt.py` | 使用 `ChatTextArea`（`on_key` 方式捕获按键）替代 `PromptTextArea`（`Binding` 拦截所有键盘输入导致无法打字） |
| `toad_conversation.py` | `ConversationWindow.can_focus = False` 防止窃取键盘焦点 |
| `main_screen.py` | 简化布局：SideBar + ToadConversation + Footer 作为 Screen 直接子级 |
| `app.tcss` | 简化 CSS，Toad 风格单列对话流 |
| `settings_screen.py` | `push_screen_wait` 改用 `self.app.run_worker()` 包裹，修复 `NoActiveWorker` 崩溃 |
| `app.py` | 适配 Toad 组件，添加 `focus_input` 辅助方法 |

### 1.3 核心设计决策

- **ChatTextArea 按键处理**：使用 `on_key` 方法而非 `Binding` + `priority=True`，后者会拦截所有键盘输入
- **Textual 容器布局**：`Center` 容器默认垂直布局导致水平组件堆叠，改用直接子级或 `Horizontal`
- **push_screen_wait 调用规范**：必须从 Worker 上下文调用，事件处理器中需用 `self.app.run_worker()` 包裹

---

## 二、流式显示去重修复

### 2.1 问题描述

LangGraph 的 `stream_mode=["messages", "updates"]` 会同时触发两种事件：
- `messages`：AIMessageChunk 流式增量
- `updates`：完整节点输出（包含 AIMessage）

两者都包含 AI 文本内容，导致界面重复显示。

### 2.2 修复方案

引入 `streaming_ai_shown` 标志位：

```python
streaming_ai_shown: bool = False

if event_type == "messages":
    if isinstance(message_chunk, AIMessageChunk):
        streaming_ai_shown = True  # 流式已显示
        # 更新流式内容...

elif event_type == 'updates':
    # streaming_ai_shown 保持 True，跳过重复文本
    if message.content and not streaming_ai_shown:
        conv.add_agent_response(message.content)  # 仅非流式才显示
    # 始终处理工具调用（不在 chunk 中）
    if message.tool_calls:
        self._process_tool_call_message(message)
    # 在 updates 块末尾才重置
    streaming_ai_shown = False
```

**关键点**：`streaming_ai_shown = False` 重置必须在 updates 处理块的**末尾**，而非开头，否则标志位在检查时已被重置为 False。

---

## 三、MarkupError 修复

### 3.1 问题描述

AI 输出内容包含方括号（如 `[pytest=1.28.0]`）时，Textual 的 `Static` 组件默认 `markup=True`，将方括号解析为 Rich 标记语法，导致 `MarkupError: Expected markup value` 异常。

### 3.2 修复方案

所有展示动态内容的 `Static` 组件统一添加 `markup=False`：

- `UserInputBlock` 中的用户输入
- `ShellResultBlock` 中的 Shell 输出
- `ToolCallHeader` 中的工具名称和参数
- `DiffBlock` 中的 diff 内容
- `FileContentBlock` 中的文件内容

同时将 `id="prompt"` 改为 `classes="block-text"`，避免 ID 冲突。

---

## 四、NoneType 错误修复

### 4.1 问题描述

LangGraph 节点返回 `None` 时，`chunk[role].get('messages', [])` 触发 `AttributeError: 'NoneType' object has no attribute 'get'`。

### 4.2 修复方案

```python
# 旧代码
for role, node_output in chunk.items():
    messages = node_output.get('messages', [])

# 新代码
for role, node_output in chunk.items():
    if node_output is None:
        continue
    messages = node_output.get('messages', []) if isinstance(node_output, dict) else []
```

---

## 五、工具调用结果 UI 优化

### 5.1 问题描述

`read` 工具直接将文件内容展示在对话流中，与 AI 回复文本混杂，容易混淆。所有工具结果默认展开，导致对话流过长。

### 5.2 修复方案

**1. 工具结果默认折叠**

`mount_result()` 方法不再自动展开，用户点击才展开查看：

```python
def mount_result(self, widget: Widget) -> None:
    content = self.query_one("#tool-content", Vertical)
    content.mount(widget)
    self._result_widgets.append(widget)
    # 不再自动展开 - 用户点击才展开
```

**2. 新增 FileContentBlock**

为 `read` 工具结果创建专用组件，带边框面板和文件路径标题，视觉上与 AI 回复区分：

```python
class FileContentBlock(VerticalScroll):
    DEFAULT_CSS = """
    FileContentBlock {
        height: auto;
        max-height: 20;
        border: round $secondary 50%;
        border-title-color: $text-secondary;
        background: $surface 30%;
        padding: 1 1 0 1;
        border-title-style: italic;
    }
    """
    def __init__(self, path: str, content: str, **kwargs) -> None:
        super().__init__(**kwargs)
        self.border_title = path  # 文件路径作为边框标题

    def compose(self) -> ComposeResult:
        yield Static(self._content, classes="block-text", markup=False)
```

---

## 六、AI 代理结构化日志系统增强

### 6.1 问题

原有日志系统：单文件无限增长、非结构化格式、无 Agent 专属日志、缺少 LLM 调用计时和工具参数记录。

### 6.2 架构重设计

```
~/.mini-opencode/logs/
├── agent_2026-05-08.log   ← Agent 行为日志（JSON Lines，按日期分割）
├── app_2026-05-08.log     ← 通用应用日志（JSON Lines，按日期分割）
└── ...
```

**设计原则：**
- 控制台仅 `WARNING+`，保护 TUI
- 文件日志使用 `structlog.processors.JSONRenderer`，每行一条合法 JSON
- 按日期分割，命名格式 `{prefix}_{YYYY-MM-DD}.log`
- Agent 专属日志器独立于根日志器，`propagate = False` 避免重复

### 6.3 公共 API

| 函数 | 用途 |
|---|---|
| `get_logger(name)` | 通用结构化日志记录器（写入 `app_{date}.log`） |
| `get_agent_logger()` | Agent 专属日志记录器，自动绑定 `component=agent` + `session_id` |

### 6.4 记录的事件类型（26 种）

| 事件 | 级别 | 记录字段 |
|---|---|---|
| `agent_initializing` | info | session_id |
| `mcp_tools_loaded` | info | tool_count |
| `tiered_memory_initialized` | info | user_id |
| `tiered_memory_init_failed` | warning | error |
| `flat_memory_initialized` | info | user_id, enabled |
| `sandbox_initialized` / `init_failed` | info/warning | error |
| `agent_initialized` | info | mode, tools, memory |
| `agent_load_failed` | error | error |
| `user_input_received` | info | mode, content_preview(200字) |
| `llm_stream_started` / `completed` | info | elapsed_seconds |
| `node_completed` | info | node |
| `ai_response` | info | content_length, streamed |
| `tool_call` | info | tool, tool_id, args_preview(500字) |
| `tool_result` | info | tool_call_id, result_length, status |
| `agent_cancelled` | warning | — |
| `agent_error` | error | error, traceback |
| `agent_turn_completed` | info | cancelled |
| `mode_toggled` | info | from_mode, to_mode |
| `agent_mode_switched` | info | mode |
| `chat_model_switched` | info | profile, model |
| `session_cleared` / `session_loaded` | info | session_id, message_count |
| `cleanup_started` / `cleanup_failed` | info/warning | error |

**JSON 日志格式示例：**

```json
{"component":"agent","session_id":"20260508_162605","tool":"bash","tool_id":"call_abc123","args_preview":"{'command': 'ls -la'}","event":"tool_call","level":"info"}
```

---

## 七、改动文件总清单

| 文件 | 改动类型 | 说明 |
|---|---|---|
| `src/mini_opencode/cli/components/toad/toad_prompt.py` | 重写 | ChatTextArea 替代 PromptTextArea |
| `src/mini_opencode/cli/components/toad/toad_conversation.py` | 修改 | can_focus=False、FileContentBlock 路由 |
| `src/mini_opencode/cli/components/toad/toad_block.py` | 修改 | markup=False、mount_result 不自动展开、新增 FileContentBlock |
| `src/mini_opencode/cli/components/toad/__init__.py` | 修改 | 导出 FileContentBlock |
| `src/mini_opencode/cli/screens/main_screen.py` | 重写 | 简化布局 |
| `src/mini_opencode/cli/screens/settings_screen.py` | 修改 | push_screen_wait 用 run_worker 包裹 |
| `src/mini_opencode/cli/app.tcss` | 重写 | Toad 风格 CSS |
| `src/mini_opencode/cli/app.py` | 修改 | 适配 Toad 组件 |
| `src/mini_opencode/cli/controllers/agent_controller.py` | 修改 | 流式去重、NoneType 修复、26种日志事件 |
| `src/mini_opencode/agents/coding_agent.py` | 修改 | 3种创建日志 |
| `src/mini_opencode/logging_config.py` | 重写 | 按日期分割、JSON格式、Agent专属日志器 |

---

## 八、关键经验总结

1. **Textual TextArea 按键处理**：使用 `on_key` 方法而非 `Binding` + `priority=True`，后者会拦截所有键盘输入
2. **Textual push_screen_wait 规范**：必须从 Worker 上下文调用，事件处理器中用 `self.app.run_worker()` 包裹
3. **Textual 容器布局选择**：`Center` 默认垂直布局，水平排列用 `Horizontal` 或直接子级
4. **LangGraph 双流去重**：`streaming_ai_shown` 标志位重置必须在 updates 块**末尾**而非开头
5. **Textual Static markup**：动态内容必须 `markup=False`，否则方括号触发 MarkupError
6. **LangGraph NoneType 容错**：节点输出可能为 None，必须 `if node_output is None: continue`
7. **工具结果折叠设计**：默认折叠仅显示工具名，点击展开查看详情，保持对话流清爽

---

## 九、测试验证

- pytest 全量测试：374 passed
- 预存在失败：2 个 Docker sandbox 测试（环境问题）、1 个 multimodal 检测测试（均与本次改动无关）
- 手动验证：日志文件 `agent_{date}.log` 正确生成，JSON 格式合法
