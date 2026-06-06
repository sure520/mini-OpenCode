# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Commands

```bash
# Install / sync dependencies
uv sync

# TUI mode — runs the Textual terminal app against a project
python -m mini_opencode /path/to/target/project

# Dev server (LangGraph Studio for graph visualization & debugging)
make dev

# Run all tests (pytest with asyncio auto-mode)
pytest

# Run a single test file
pytest tests/test_coding_agent.py

# Lint (ruff, E/F/W rules only)
ruff check src/

# Type check (mypy strict mode)
mypy src/

# Run with coverage report
pytest --cov=mini_opencode --cov-report=html
```

## Architecture

mini-OpenCode is a LangGraph-based AI coding agent with a Textual TUI interface.

### Layered structure

```
CLI (Textual TUI) ── AgentController ── LangGraph agent graph ── LLM
                           │
                           ├── SessionManager (SQLite checkpointer via SqliteSaver)
                           ├── MemoryService / TieredMemoryManager (Mem0)
                           ├── ModelGateway (LiteLLM Router with capability routing)
                           └── SandboxManager (Docker isolation, optional)
```

### Key modules

- **`src/mini_opencode/agents/`** — Agent graph definitions. Three modes exist:
  - `create_coding_agent` (single-agent with tools, the default and most-used path)
  - `CodingWorkflowRunner` (Plan-Code-Test-Fix DAG)
  - `SubagentsWorkflowRunner` (Supervisor-Worker with HITL interrupts)
- **`src/mini_opencode/cli/controllers/agent_controller.py`** — The central orchestrator. All agent modes, tool call processing, memory, session management, and cancellation flow through here ~1050 lines. Streaming output is delegated to `StreamingHandler`; tool call display to `ToolCallHandler`.
- **`src/mini_opencode/cli/`** — Textual TUI. `ConsoleApp` is the App shell; `MainScreen` holds the Toad layout (sidebar + conversation blocks). The Toad component family (`ToadConversation`, `ToadBlock`, `ToadPrompt`, `ToadSidebar`) handles all chat rendering.
- **`src/mini_opencode/services/model_gateway.py`** — Capability-aware model routing. `CapabilityRouter` splits models into text-only vs multimodal pools. Wraps LiteLLM `Router` for load balancing, failover, and retry.
- **`src/mini_opencode/config/config.py`** — YAML config loader with `$ENV_VAR` expansion and thread-safe caching. `reset_config_cache()` allows runtime config updates from the TUI settings screen.
- **`src/mini_opencode/project.py`** — Singleton `Project` holding the target directory the agent operates on. Initialized from `PROJECT_ROOT` env var or CWD.
- **`src/mini_opencode/tools/`** — LangChain `@tool`-decorated functions. Tools are registered via MCP (`tools/mcp/mcp_manager.py`) and passed as `plugin_tools` to `create_coding_agent`.

### Agent execution flow (single-agent mode)

1. User submits message via `ToadPrompt` → `AgentController.handle_user_input()`
2. `_handle_single_agent_input()` calls `self._coding_agent.astream()` with `stream_mode=["messages", "updates"]`
3. `messages` events yield `AIMessageChunk` tokens — streamed to `ToadConversation` via `MarkdownStream`
4. `updates` events yield complete node outputs — tool calls extracted, `ToolCallBlock` widgets created
5. `ToolMessage` results routed to matching `ToolCallBlock` by `tool_call_id`
6. A `streaming_ai_shown` flag prevents duplicate content rendering between messages and updates phases

### Cancellation pattern

`AgentController._cancelled` is checked in every streaming loop and message handler. `asyncio.sleep(0)` yields the event loop at each iteration so cancellation can be detected. `ConsoleApp.action_stop_agent()` sets the flag and cancels the Textual `Worker`.

### Memory architecture

Two tiers, selected by `memory.tiered.enabled` in config:
- **Flat**: `MemoryService` wraps Mem0 directly (add/search/get_all)
- **Tiered**: `TieredMemoryManager` manages ShortTermMemory (last N messages), WorkingMemory (task contexts with TTL), and LongTermMemory (Mem0 with decay + importance scoring)

### Model gateway configuration

When `models.gateway.enabled: true`, `model_pool` config is used (text_models + multimodal_models lists). `init_chat_model_with_gateway()` builds a LiteLLM Router from the pool. When disabled, legacy `models.chat_model` / `models.vlm_model` config is used instead.

The `models.agent_modes` section maps agent modes (coding, debugger, tester, manager) to primary/fallback model selections. Runtime model switching is supported via `AgentController.switch_chat_model()`.

### Checkpoint sanitization

`AgentController._sanitize_checkpoint()` runs before each user input turn. It scans the LangGraph checkpoint for AIMessages with `tool_calls` that lack matching `ToolMessage` responses (happens when a previous turn was cancelled mid-execution) and clears the orphaned `tool_calls` to prevent LLM API 400 errors.


