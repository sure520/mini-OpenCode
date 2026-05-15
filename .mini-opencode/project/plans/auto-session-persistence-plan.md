# 自动会话持久化与恢复 — 实现计划

## 概述

在项目重启时自动检测并恢复上次的会话，支持 TUI 和 API 两种模式，用户可通过配置项选择是否启用。

---

## 1. 配置项设计

### 1.1 新增配置字段

在 `config.yaml` 的顶层新增 `session` 配置节：

```yaml
session:
  auto_resume: true          # 是否在启动时自动恢复上次会话
  # 可选扩展（本次不实现，预留）：
  # max_sessions: 50         # 保留的最大会话数
  # auto_save_interval: 300  # 自动保存间隔（秒）
```

### 1.2 修改文件

| 文件 | 修改内容 |
|------|----------|
| `config.example.yaml` | 添加 `session.auto_resume` 示例配置 |
| `config.yaml` | 添加 `session.auto_resume: true` |

---

## 2. 核心机制：上次会话 ID 持久化

### 2.1 问题分析

当前每次启动生成全新的 `session_id`（基于时间戳），没有机制记住"上次用的是哪个 session_id"。需要将"上次活跃的 session_id"持久化到磁盘。

### 2.2 方案：`last_session.txt`

在 `~/.mini-opencode/` 目录下维护一个 `last_session.txt` 文件，内容仅为上次的 session_id。

**为什么不用 YAML 配置？**
- 配置是用户管理的，不应被程序频繁写入
- session_id 是运行时状态，不是用户配置
- 独立文件更清晰，易于调试

### 2.3 新增模块：`SessionPersistence`

**文件**: `src/mini_opencode/services/session_persistence.py`

```python
"""Persist and restore the last active session ID across restarts."""

from __future__ import annotations

from pathlib import Path


class SessionPersistence:
    """Read/write the last active session ID to a marker file."""

    MARKER_DIR = Path.home() / ".mini-opencode"
    MARKER_FILE = MARKER_DIR / "last_session.txt"

    @classmethod
    def save_last_session(cls, session_id: str) -> None:
        """Write the session ID to the marker file."""
        cls.MARKER_DIR.mkdir(parents=True, exist_ok=True)
        cls.MARKER_FILE.write_text(session_id.strip(), encoding="utf-8")

    @classmethod
    def load_last_session(cls) -> str | None:
        """Read the last session ID from the marker file.
        
        Returns None if the file doesn't exist or is empty.
        """
        if not cls.MARKER_FILE.exists():
            return None
        content = cls.MARKER_FILE.read_text(encoding="utf-8").strip()
        return content if content else None

    @classmethod
    def clear_last_session(cls) -> None:
        """Remove the marker file (used when user explicitly clears session)."""
        if cls.MARKER_FILE.exists():
            cls.MARKER_FILE.unlink()
```

---

## 3. TUI 模式自动恢复

### 3.1 修改 `AgentController.__init__()`

**文件**: `src/mini_opencode/cli/controllers/agent_controller.py`

**修改内容**:

1. 在 `__init__()` 中，不再直接生成新的 session_id，而是先尝试从 `SessionPersistence` 加载上次的 session_id
2. 如果加载成功且 `auto_resume` 配置为 true，则使用该 session_id；否则生成新的

```python
# 在 __init__() 中，替换第 78 行：
# 旧代码：
# self._session_id = datetime.datetime.now().strftime('%Y%m%d_%H%M%S')
# 新代码：
self._session_id = self._resolve_session_id()

# 新增方法：
def _resolve_session_id(self) -> str:
    """Determine the session ID at startup.
    
    If auto_resume is enabled and a last session exists, reuse it.
    Otherwise, generate a new timestamp-based ID.
    """
    from mini_opencode.config import get_config_section
    from mini_opencode.services.session_persistence import SessionPersistence
    
    auto_resume = get_config_section(['session', 'auto_resume'])
    if auto_resume is None:
        auto_resume = True  # 默认启用
    
    if auto_resume:
        last_id = SessionPersistence.load_last_session()
        if last_id:
            self._log.info("resuming_session", session_id=last_id)
            return last_id
    
    return datetime.datetime.now().strftime('%Y%m%d_%H%M%S')
```

### 3.2 修改 `AgentController.init_agent()` — 自动恢复消息历史

**文件**: `src/mini_opencode/cli/controllers/agent_controller.py`

**修改内容**:

在 `init_agent()` 方法的末尾（agent 初始化完成后），添加自动恢复逻辑：

```python
# 在 init_agent() 中，在 "Show a single clean welcome line" 之前插入：

# --- Auto-resume: restore messages if resuming a previous session ---
if self._session_id and self._session_id != datetime.datetime.now().strftime('%Y%m%d_%H%M%S'):
    try:
        # 1. 从 HistoryManager 加载消息历史
        messages = self.history_manager.load_session(self._session_id)
        if messages:
            # 2. 通过 load_session() 恢复 UI 和 checkpointer 状态
            await self.load_session(self._session_id, messages)
            self._log.info("session_auto_resumed", message_count=len(messages))
            # 修改欢迎语为恢复提示
            conv.add_agent_response(
                f"**Session restored.** {tool_count} tools | memory {mem_status} | mode `{self._mode}`"
            )
            self.is_generating = False
            if hasattr(self.app, 'focus_input'):
                self.app.focus_input()
            self._log.info("agent_initialized_with_resume", 
                          session_id=self._session_id, 
                          messages=len(messages))
            return  # 跳过下面的普通欢迎语
    except Exception as e:
        self._log.warning("session_auto_resume_failed", error=str(e))
        # 恢复失败时生成新 session_id
        self._session_id = datetime.datetime.now().strftime('%Y%m%d_%H%M%S')
```

### 3.3 修改 `AgentController.save_current_history()` — 持久化 session_id

**文件**: `src/mini_opencode/cli/controllers/agent_controller.py`

**修改内容**:

在 `save_current_history()` 方法的末尾，添加保存 session_id 的逻辑：

```python
async def save_current_history(self) -> None:
    """Save the current session history."""
    if not self._coding_agent:
        return

    config = {"configurable": {"thread_id": self._session_id}}
    try:
        state = await self._coding_agent.aget_state(config)
        if state and hasattr(state, "values"):
            messages = state.values.get("messages", [])
            if messages:
                self.history_manager.save_session(
                    messages, self._session_id, project_root=project.root_dir
                )
                # +++ 新增：每次保存历史时，同步更新 last_session.txt +++
                from mini_opencode.services.session_persistence import SessionPersistence
                SessionPersistence.save_last_session(self._session_id)
    except Exception:
        pass
```

### 3.4 修改 `AgentController.clear_session()` — 清除 last_session

**文件**: `src/mini_opencode/cli/controllers/agent_controller.py`

**修改内容**:

在 `clear_session()` 方法中，生成新 session_id 后清除 last_session 记录：

```python
def clear_session(self) -> None:
    """Reset the agent session."""
    self._log.info("session_cleared", old_session_id=self._session_id)
    self._terminal_tool_calls = []
    self._file_modification_tool_calls = {}
    self._session_id = datetime.datetime.now().strftime('%Y%m%d_%H%M%S')
    # +++ 新增：清除 last_session 记录 +++
    from mini_opencode.services.session_persistence import SessionPersistence
    SessionPersistence.clear_last_session()
    # ... 其余代码不变 ...
```

### 3.5 修改 `ConsoleApp.on_mount()` — 显示恢复状态

**文件**: `src/mini_opencode/cli/app.py`

**修改内容**:

在 `on_mount()` 中，添加一个状态指示，让用户知道正在尝试恢复会话：

```python
def on_mount(self) -> None:
    self.register_theme(DARK_THEME)
    self.register_theme(LIGHT_THEME)
    self.theme = "dark" if is_dark_mode() else "light"
    self.sub_title = str(project.root_dir)

    screen = MainScreen()
    self._main_screen = screen
    self.push_screen(screen)

    self.is_generating = True

    # +++ 新增：检查是否启用了 auto_resume +++
    from mini_opencode.config import get_config_section
    auto_resume = get_config_section(['session', 'auto_resume'])
    if auto_resume is None:
        auto_resume = True
    if auto_resume:
        from mini_opencode.services.session_persistence import SessionPersistence
        last_id = SessionPersistence.load_last_session()
        if last_id:
            # 在 conversation 中显示恢复提示
            try:
                conv = screen.query_one("#toad-conversation")
                conv.add_agent_response("🔄 **Restoring previous session...**")
            except Exception:
                pass

    asyncio.create_task(self.agent_controller.init_agent())
    self.set_interval(2.0, self._check_system_theme)
```

---

## 4. API 模式自动恢复

### 4.1 修改 `server/deps.py`

**文件**: `src/mini_opencode/server/deps.py`

**修改内容**:

1. 在模块级别，初始化 `_session_id` 时尝试从 `SessionPersistence` 恢复
2. 在 `reset_session()` 中更新 last_session

```python
# 替换第 43 行：
# 旧代码：
# _session_id: str = datetime.datetime.now().strftime('%Y%m%d_%H%M%S')
# 新代码：
_session_id: str = _resolve_initial_session_id()

# 新增辅助函数：
def _resolve_initial_session_id() -> str:
    """Determine the initial session ID for the API server."""
    from mini_opencode.config import get_config_section
    from mini_opencode.services.session_persistence import SessionPersistence
    
    auto_resume = get_config_section(['session', 'auto_resume'])
    if auto_resume is None:
        auto_resume = True
    
    if auto_resume:
        last_id = SessionPersistence.load_last_session()
        if last_id:
            logger.info("api_resuming_session", session_id=last_id)
            return last_id
    
    return datetime.datetime.now().strftime('%Y%m%d_%H%M%S')
```

修改 `reset_session()` 函数：

```python
def reset_session() -> str:
    """Reset the session, creating a new session ID and reinitializing the agent."""
    global _agent, _checkpointer, _session_id

    _checkpointer = MemorySaver()
    _session_id = datetime.datetime.now().strftime('%Y%m%d_%H%M%S')
    
    # +++ 新增：清除 last_session +++
    from mini_opencode.services.session_persistence import SessionPersistence
    SessionPersistence.clear_last_session()

    # Reinitialize agent with new checkpointer
    _agent = None
    get_agent()

    # Reset tiered memory session
    if _tiered_memory:
        _tiered_memory.clear_session()
        _tiered_memory.short_term.set_session(_session_id)

    return _session_id
```

### 4.2 修改 `server/api/agui.py` — 在 AG-UI 端点中恢复消息

**文件**: `src/mini_opencode/server/api/agui.py`

**修改内容**:

在 `coding_agent_endpoint()` 中，当接收到请求时，如果 thread_id 匹配上次会话且 checkpointer 中有状态，则自动恢复：

```python
# 在 coding_agent_endpoint() 中，在获取 agent 之后、astream 之前添加：

# +++ 新增：如果 thread_id 是上次会话，自动恢复 checkpointer 状态 +++
from mini_opencode.server.deps import get_session_id
from mini_opencode.services.session_persistence import SessionPersistence

last_id = SessionPersistence.load_last_session()
if last_id and thread_id == last_id:
    # 检查 checkpointer 中是否已有该 thread 的状态
    try:
        state = await agent.aget_state({"configurable": {"thread_id": thread_id}})
        if state and hasattr(state, "values") and state.values.get("messages"):
            log.info("agui_session_auto_resumed", thread_id=thread_id)
    except Exception:
        pass
```

---

## 5. 消息历史与 Checkpointer 状态一致性

### 5.1 关键设计决策

**恢复流程**：

1. 启动时，`AgentController._resolve_session_id()` 从 `last_session.txt` 读取 session_id
2. `init_agent()` 初始化 checkpointer（SqliteSaver）
3. 如果 session_id 是旧的（非当前时间戳），调用 `history_manager.load_session()` 加载 JSON 历史
4. 调用 `self.load_session(session_id, messages)` 将消息注入 checkpointer 并重建 UI

**为什么需要同时使用 HistoryManager 和 Checkpointer？**

- **Checkpointer (SqliteSaver)**：存储 LangGraph 的完整状态（包括中间节点输出、工具调用结果等），用于恢复 agent 的执行上下文
- **HistoryManager (JSON)**：存储消息列表，用于快速重建 UI 显示
- 两者互补：`load_session()` 通过 `aupdate_state()` 将消息写回 checkpointer，确保状态一致

### 5.2 边界情况处理

| 场景 | 处理方式 |
|------|----------|
| `last_session.txt` 存在但对应的 JSON 文件已被删除 | 捕获 `FileNotFoundError`，生成新 session_id |
| Checkpointer 中已有该 thread 的状态 | `load_session()` 的 `aupdate_state()` 会追加消息，不会覆盖已有状态 |
| 用户手动通过 SessionsScreen 恢复其他会话 | 更新 `last_session.txt` 指向新恢复的会话 |
| 用户清除会话（clear_session） | 删除 `last_session.txt` |
| 首次启动（无 last_session.txt） | 正常生成新 session_id |

---

## 6. 修改文件清单

| # | 文件 | 修改类型 | 说明 |
|---|------|----------|------|
| 1 | `src/mini_opencode/services/session_persistence.py` | **新建** | SessionPersistence 类，读写 last_session.txt |
| 2 | `src/mini_opencode/cli/controllers/agent_controller.py` | 修改 | 4 处修改：`__init__`、`init_agent`、`save_current_history`、`clear_session` |
| 3 | `src/mini_opencode/cli/app.py` | 修改 | `on_mount()` 添加恢复状态提示 |
| 4 | `src/mini_opencode/server/deps.py` | 修改 | session_id 初始化逻辑、reset_session |
| 5 | `src/mini_opencode/server/api/agui.py` | 修改 | AG-UI 端点自动恢复检查 |
| 6 | `config.yaml` | 修改 | 添加 `session.auto_resume: true` |
| 7 | `config.example.yaml` | 修改 | 添加 `session` 配置节示例 |

---

## 7. 实现步骤与依赖关系

```
Step 1: 新建 SessionPersistence 服务
  └── 文件: src/mini_opencode/services/session_persistence.py
  └── 依赖: 无
  └── 类型: coder

Step 2: 添加配置项
  └── 文件: config.yaml, config.example.yaml
  └── 依赖: 无
  └── 类型: coder

Step 3: 修改 AgentController — session_id 解析
  └── 文件: agent_controller.py
  └── 修改: __init__() 中的 _resolve_session_id()
  └── 依赖: Step 1, Step 2
  └── 类型: coder

Step 4: 修改 AgentController — init_agent 自动恢复
  └── 文件: agent_controller.py
  └── 修改: init_agent() 末尾添加恢复逻辑
  └── 依赖: Step 3
  └── 类型: coder

Step 5: 修改 AgentController — save/clear 持久化 session_id
  └── 文件: agent_controller.py
  └── 修改: save_current_history(), clear_session()
  └── 依赖: Step 1
  └── 类型: coder

Step 6: 修改 ConsoleApp.on_mount() — 恢复提示
  └── 文件: app.py
  └── 依赖: Step 1
  └── 类型: coder

Step 7: 修改 API 模式
  └── 文件: server/deps.py, server/api/agui.py
  └── 依赖: Step 1, Step 2
  └── 类型: coder

Step 8: 测试
  └── 依赖: Step 1-7
  └── 类型: tester
```

### 执行顺序建议

```
Step 1 ──→ Step 2 ──→ Step 3 ──→ Step 4 ──→ Step 5
                                      │
                                      └──→ Step 6 (可并行)
                                      
Step 7 可在 Step 3 之后开始（与 Step 4-6 并行）

Step 8 在所有步骤完成后执行
```

---

## 8. 潜在风险与注意事项

### 8.1 风险

1. **Checkpointer 状态冲突**：如果 `load_session()` 调用 `aupdate_state()` 时，checkpointer 中已有该 thread 的旧状态，可能导致消息重复。需要确保 `load_session()` 先清空再写入，或使用 `update_state()` 的 `as_node` 参数精确控制。

2. **TieredMemory 状态恢复**：`TieredMemoryManager` 的 `short_term.set_session()` 在恢复时需要正确设置。当前 `load_session()` 已处理此逻辑。

3. **Workflow/Subagents 模式**：这些模式使用不同的 graph 对象（`_workflow_runner`、`_subagents_runner`），恢复时需确保它们也正确初始化。当前 `init_agent()` 中已初始化这些 runner，但恢复消息时只操作 `_coding_agent`。

4. **并发写入 last_session.txt**：目前只有单用户场景，不存在并发问题。如果未来支持多实例，需考虑文件锁。

### 8.2 注意事项

1. **不要修改 `config.yaml` 中的 session_id**：session_id 是运行时状态，不应写入用户配置
2. **`last_session.txt` 只保存一个 ID**：不保存消息内容，消息内容在 `~/.mini-opencode/projects/{slug}/history/` 中
3. **恢复失败时的降级策略**：如果恢复过程中任何步骤失败，应生成新的 session_id 并正常启动，而不是崩溃
4. **日志记录**：所有恢复操作应有清晰的日志，便于调试

### 8.3 开放问题

1. **是否需要支持"恢复最近 N 个会话"的选择？** 当前设计只恢复"上次"会话。如果需要恢复更早的会话，用户仍可通过 SessionsScreen 手动选择。
2. **API 模式下，多个客户端使用不同 thread_id 时如何处理？** 当前 API 模式使用全局 `_session_id`，自动恢复只影响这个全局 ID。如果前端使用自定义 thread_id，自动恢复不会干扰。
3. **是否需要自动保存定时器？** 当前只在每次用户交互完成后保存（`save_current_history()`）。对于长时间运行的任务，可以考虑添加定时自动保存，但本次不实现。

---

## 9. 测试计划

### 9.1 单元测试

| 测试用例 | 描述 |
|----------|------|
| `test_session_persistence_save_load` | 保存 session_id 后能正确加载 |
| `test_session_persistence_clear` | 清除后 load 返回 None |
| `test_session_persistence_file_not_found` | 文件不存在时返回 None |
| `test_resolve_session_id_auto_resume_enabled` | auto_resume=true 且 last_session 存在时返回该 ID |
| `test_resolve_session_id_auto_resume_disabled` | auto_resume=false 时生成新 ID |
| `test_resolve_session_id_no_last_session` | 无 last_session 时生成新 ID |

### 9.2 集成测试

| 测试用例 | 描述 |
|----------|------|
| `test_tui_auto_resume_on_startup` | 启动 TUI，验证自动恢复上次会话 |
| `test_tui_auto_resume_with_messages` | 有消息历史的会话恢复后 UI 正确显示 |
| `test_tui_clear_session_clears_last_session` | 清除会话后 last_session.txt 被删除 |
| `test_api_auto_resume_session_id` | API 模式启动时 session_id 正确恢复 |
| `test_auto_resume_disabled` | 配置关闭时每次启动新会话 |

### 9.3 手动测试场景

1. 启动 TUI → 发送几条消息 → 退出 → 重新启动 → 验证会话自动恢复
2. 启动 TUI → 发送消息 → 通过 SessionsScreen 切换到其他会话 → 退出 → 重新启动 → 验证恢复的是最后使用的会话
3. 启动 TUI → 清除会话 → 退出 → 重新启动 → 验证是新会话
4. 设置 `session.auto_resume: false` → 启动 → 退出 → 重新启动 → 验证是新会话
5. 删除 `last_session.txt` → 启动 → 验证是新会话
