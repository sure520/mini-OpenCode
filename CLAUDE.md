# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Commands

```bash
# Install / sync dependencies
uv sync

# TUI mode — runs the Textual terminal app against a project
python -m mini_opencode /path/to/target/project

# Dev server — single-agent mode (LangGraph Studio)
make dev

# Dev server — workflow DAG mode (Plan-Code-Test-Fix)
make dev-workflow

# Dev server — subagents mode (Supervisor-Worker)
make dev-subagents

# Run all tests (pytest with asyncio auto-mode, 45 test files)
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
CLI (Textual TUI)
  ConsoleApp ── MainScreen ── Toad Components
       │
  AgentController ── LangGraph agent graph ── LLM
       │                  │
       │            Middleware Pipeline
       │              ├── MemoryMiddleware (prefetch / inject / sync)
       │              ├── MessageValidationMiddleware
       │              └── ToolErrorEnhancer
       │
       ├── SessionManager (SQLite checkpointer via SqliteSaver)
       ├── MemoryManager / TieredMemoryManager (Mem0 + file store)
       ├── ModelGateway (LiteLLM Router with capability routing)
       ├── ContextWindowManager (token counting + budget + compression)
       ├── TokenTracker (session cost estimation)
       └── SandboxManager (Docker isolation, optional)
```

### Key modules

- **`src/mini_opencode/agents/`** — Agent graph definitions. Three modes exist:
  - `create_coding_agent` (single-agent with tools, the default and most-used path)
  - `SubagentsWorkflowRunner` (Supervisor-Worker with 5 subagents: PLANNER, EXPLORE, CODER, TESTER, DEBUGGER; supports HITL interrupts via `question` tool)
  - Workflow DAG mode (Plan-Code-Test-Fix with conditional transitions, up to 3 iterations)
- **`src/mini_opencode/agents/middleware/`** — Pluggable LangGraph middleware:
  - `MemoryMiddleware` — lifecycle hooks for memory prefetch, context injection, post-turn sync
  - `MessageValidationMiddleware` — fixes incomplete tool_call sequences in checkpoints
  - `ToolErrorEnhancer` — structured error hints for LLM self-recovery
- **`src/mini_opencode/agents/subagents/`** — Multi-agent Supervisor-Worker system:
  - `registry.py` — `SubagentSpec` definitions (PLANNER, EXPLORE, CODER, TESTER, DEBUGGER)
  - `builder.py` — builds subagent graphs with dispatched tools
  - `supervisor.py` — DAG construction + `question_handler` for HITL
  - `runner.py` — `SubagentsWorkflowRunner` with stream/resume support
- **`src/mini_opencode/cli/controllers/agent_controller.py`** — The central orchestrator (~1097 lines). All agent modes, tool call processing, memory, session management, model switching, and cancellation flow through here. Streaming output is delegated to `StreamingHandler`; tool call display to `ToolCallHandler`.
- **`src/mini_opencode/cli/controllers/command_controller.py`** — 14 slash commands: `/clear`, `/new`, `/resume`, `/exit`, `/quit`, `/export [md|json]`, `/logs`, `/mcp-reload`, `/mcp-status`, `/skills`, `/workflow`, `/memory`, `/model`, `/sandbox`
- **`src/mini_opencode/cli/`** — Textual TUI. `ConsoleApp` is the App shell (with signal handling + graceful shutdown); `MainScreen` holds the Toad layout (sidebar + conversation blocks). The Toad component family (`ToadConversation`, `ToadBlock`, `ToadPrompt`, `ToadSidebar`, `ToadThrobber`, `PlanView`, `SlashCommandMenu`, `StatusBar`) handles all chat rendering. Additional screens: `AddModelScreen`, `FuzzyFilePicker`, `SessionsScreen`, `SettingsScreen`.
- **`src/mini_opencode/services/model_gateway.py`** — Capability-aware model routing. `CapabilityRouter` splits models into text-only vs multimodal pools. Wraps LiteLLM `Router` for load balancing, failover, and retry.
- **`src/mini_opencode/config/config.py`** — YAML config loader with `$ENV_VAR` expansion and thread-safe caching. `reset_config_cache()` allows runtime config updates from the TUI settings screen.
- **`src/mini_opencode/config/config_writer.py`** — Safe YAML writing for model profiles and agent mode persistence.
- **`src/mini_opencode/project.py`** — Singleton `Project` holding the target directory the agent operates on. Initialized from `PROJECT_ROOT` env var or CWD.
- **`src/mini_opencode/tools/`** — LangChain `@tool`-decorated functions. Tools are registered via MCP (`tools/mcp/mcp_manager.py`) and passed as `plugin_tools` to `create_coding_agent`. Includes: file (read/write/edit), fs (grep/ls/tree/ignore), terminal (bash), web (search/crawl), sandbox, todo, date, question (HITL), reminders.

### Agent execution flow (single-agent mode)

1. User submits message via `ToadPrompt` → `AgentController.handle_user_input()`
2. `_sanitize_checkpoint()` clears orphaned `tool_calls` from cancelled turns
3. `_handle_single_agent_input()` calls `self._coding_agent.astream()` with `stream_mode=["messages", "updates"]`
4. `messages` events yield `AIMessageChunk` tokens — streamed to `ToadConversation` via `MarkdownStream`; `StreamingContextScrubber` filters memory-context tags
5. `updates` events yield complete node outputs — tool calls extracted, `ToolCallBlock` widgets created
6. `ToolMessage` results routed to matching `ToolCallBlock` by `tool_call_id`
7. `TokenTracker` accumulates token counts and cost estimates per turn
8. A `streaming_ai_shown` flag prevents duplicate content rendering between messages and updates phases

### Cancellation pattern

`AgentController._cancelled` is checked in every streaming loop and message handler. `asyncio.sleep(0)` yields the event loop at each iteration so cancellation can be detected. `ConsoleApp.action_stop_agent()` sets the flag and cancels the Textual `Worker`. Signal handlers (SIGINT/SIGTERM) in `ConsoleApp` trigger graceful shutdown with cleanup.

### Memory architecture

Multiple memory layers, selected by config:
- **MemoryManager** (new, default): Provider-based orchestration
  - `MemoryStore` — file persistence to `.mini-opencode/memory/MEMORY.md` + `USER.md`
  - `Mem0Provider` — vector-based semantic search via Mem0 (when available)
  - `LocalMemoryProvider` — SQLite fallback when Mem0 is unavailable
  - `MemoryMiddleware` — LangGraph lifecycle hooks: prefetch before agent, inject context into system prompt, sync after agent
- **TieredMemoryManager** (legacy, `memory.tiered.enabled: true`): Three-layer system
  - `ShortTermStore` — current session messages (capacity: 100)
  - `WorkingStore` — task contexts with 24h TTL (capacity: 10)
  - Long-term via Mem0 with `DecayCalculator` + `ImportanceScorer`
- **ContextCompressor**: Multi-stage intelligent compression triggered when token count exceeds 50% of context window budget
- **Memory Security**: `scan_memory_content` detects injection/exfiltration attempts in memory entries

### Model gateway configuration

When `models.gateway.enabled: true`, `model_pool` config is used (text_models + multimodal_models lists). `init_chat_model_with_gateway()` builds a LiteLLM Router from the pool. When disabled, legacy `models.chat_model` / `models.vlm_model` config is used instead.

The `models.agent_modes` section maps agent modes (coding, debugger, tester, manager) to primary/fallback model selections. Runtime model switching is supported via `AgentController.switch_chat_model()` → rebuilds the agent in-place. Model profiles can be added/removed/switched from the TUI via `AddModelScreen`.

### Checkpoint sanitization

`AgentController._sanitize_checkpoint()` runs before each user input turn. It scans the LangGraph checkpoint for AIMessages with `tool_calls` that lack matching `ToolMessage` responses (happens when a previous turn was cancelled mid-execution) and clears the orphaned `tool_calls` to prevent LLM API 400 errors. The `MessageValidationMiddleware` provides additional checkpoint-level fixes for incomplete tool_call sequences.

### Context window management

`ContextWindowManager` tracks token usage across the conversation. When usage exceeds the configured budget threshold, it triggers `ContextCompressor` to intelligently compress older messages while preserving critical context (tool results, recent exchanges). `SlidingWindowManager` provides an alternative sliding-window approach.

### Error analysis & self-healing

`ErrorClassifier` pattern-matches tool errors into categories (syntax, runtime, import, test, etc.). `SelfHealingRetryLoop` can automatically retry failed tool calls with fix suggestions. `ToolErrorEnhancer` wraps tool errors with structured hints to guide the LLM toward recovery.


