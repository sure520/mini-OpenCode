# Architecture Overview: mini-OpenCode

This document provides a high-level overview of the mini-OpenCode architecture, development practices, and project structure to assist developers and AI agents in understanding and contributing to the codebase.

## 1. Project Overview
mini-OpenCode is a lightweight, experimental AI Coding Agent inspired by Deer-Code and OpenCode. It leverages **LangGraph** to implement a stateful, iterative reasoning loop for code development, with a **Textual** TUI as its primary interface.

### Core Architecture
- **State Management**: Uses `CodingAgentState` (extending LangGraph's `MessagesState`) to track conversation history, a persistent list of `todos`, and memory context. Extended `MultiAgentState` and `SubagentsState` support multi-agent coordination with subtask management.
- **Agent Logic**: The core agent is defined in `src/mini_opencode/agents/coding_agent.py`, using `create_agent` from LangGraph.
- **Multi-Agent System (Subagents)**: Supervisor-Worker collaboration pattern (`src/mini_opencode/agents/subagents/`) with 5 specialized subagents:
  - **PLANNER**: Read-only exploration + `write_plan_tool` for task decomposition
  - **EXPLORE**: Read-only codebase exploration
  - **CODER**: Code generation focused on read/write/edit operations
  - **TESTER**: Test execution and validation via `bash` + `read`
  - **DEBUGGER**: Error analysis and fix generation via `read` + `edit`
- **HITL Interrupts**: Subagents can raise `__interrupt__` via the `question` tool, rendered as a `QuestionCard` in the TUI; the supervisor resumes with `Command(resume=answer)`.
- **Middleware Pipeline**: Pluggable LangGraph middleware (`src/mini_opencode/agents/middleware/`):
  - `MemoryMiddleware` — lifecycle hooks (`abefore_agent`, `awrap_model_call`, `aafter_agent`) for memory prefetch, context injection, and post-turn sync
  - `MessageValidationMiddleware` — fixes incomplete `tool_calls` sequences in checkpoints
  - `ToolErrorEnhancer` — structured error hints to help the LLM recover from tool failures
- **Tiered Memory Layer**: Multi-layer memory architecture (`src/mini_opencode/services/memory/`):
  - **MemoryManager** (new): Provider-based orchestration with `MemoryStore` (file persistence to `MEMORY.md` / `USER.md`) + pluggable providers (`Mem0Provider` or `LocalMemoryProvider`)
  - **TieredMemoryManager** (legacy): Three-layer system — ShortTermStore (capacity: 100), WorkingStore (24h TTL, capacity: 10), Long-term (Mem0 with decay + importance scoring)
  - **ContextCompressor**: Multi-stage intelligent compression when token count exceeds 50% of context window
  - **Memory Security**: Injection/exfiltration scanning via `scan_memory_content`
  - **StreamingContextScrubber**: Filters memory-context tags from streaming output
- **Sandbox Execution**: Docker container isolation (`src/mini_opencode/tools/sandbox/`) for safe command execution with resource limits and network isolation.
- **TUI Interface**: Terminal-based interface built with **Textual** (`src/mini_opencode/cli/`) — the sole and primary interface.
- **Tooling System**: A modular toolset in `src/mini_opencode/tools/` covering file I/O, filesystem navigation, shell execution, sandbox, web research, todo management, date, and HITL question asking.
- **Skills System**: A dynamic system (`src/mini_opencode/skills/`) that loads specialized instructions and resources from the `skills/` directory with dependency-aware topological loading.
- **MCP Security Governance**: Comprehensive MCP server management with audit logging, permission control, and security validation (`src/mini_opencode/tools/mcp/`).
- **Evaluation Framework** (`evaluation/`): Standalone evaluation system with datasets (SWE-bench, PRDBench, OctoCodingBench), judges, adapters, and report generation.

### TUI Components (Textual)
The TUI layer (`src/mini_opencode/cli/`) includes:
- **ConsoleApp** (`app.py`): App shell with signal handling (SIGINT/SIGTERM) and graceful shutdown
- **MainScreen** (`screens/main_screen.py`): Toad layout — sidebar + conversation blocks
- **Toad Component Family** (`components/toad/`):
  - `ToadConversation` — chat message rendering
  - `ToadBlock` — individual message block (AI / user / tool)
  - `ToadPrompt` — chat input area
  - `ToadSidebar` — file/session navigation
  - `ToadThrobber` — streaming progress indicator
  - `PlanView` — subagent plan display
  - `SlashCommandMenu` — command autocomplete popup
  - `StatusBar` — model/token/session info bar
- **TerminalView** (`components/terminal/`): Terminal output with mouse selection + `ResizeGrip` for vertical resizing
- **EditorTabs** (`components/editor/`): Tab-based code viewer
- **TodoListView** (`components/todo/`): Task management view
- **WorkflowView** (`components/workflow/`): Subagent DAG progress visualization
- **Screens**: `AddModelScreen`, `FuzzyFilePicker`, `SessionsScreen`, `SettingsScreen`

### Controllers
- **AgentController** (`controllers/agent_controller.py`, ~1097 lines): Central orchestrator — all agent modes, tool call processing, memory, session management, cancellation, model switching
- **CommandController** (`controllers/command_controller.py`): 14 slash commands (`/clear`, `/new`, `/resume`, `/exit`, `/export`, `/logs`, `/mcp-reload`, `/mcp-status`, `/skills`, `/workflow`, `/memory`, `/model`, `/sandbox`, `/quit`)
- **StreamingHandler** (`controllers/streaming_handler.py`): Token streaming to ToadConversation via MarkdownStream
- **ToolCallHandler** (`controllers/tool_call_handler.py`): Tool call display + ToolMessage routing to matching ToolCallBlock
- **SuggestionController** (`controllers/suggestion_controller.py`): Contextual suggestion logic

### Task Cancellation Architecture
The application implements a robust task cancellation mechanism:

- **Cancellation Flag**: `AgentController._cancelled` flag is checked at multiple points during agent execution
- **Worker Management**: Textual `Worker` objects are used to run agent tasks asynchronously, with proper cancellation handling
- **State Propagation**: `is_generating` state flows through: `App` → `ChatView` → `ChatInput` → Button UI
- **Immediate Response**: `asyncio.sleep(0)` is used in tight loops to allow immediate cancellation detection
- **Graceful Shutdown**: All message processing methods check the cancellation flag and return early when cancelled; signal handlers (SIGINT/SIGTERM) trigger cleanup

## 2. Build & Commands
The project uses **uv** as its primary package manager.

### Development Commands
- **Install Dependencies**: `uv sync` or `make install`
- **Build Package**: `uv build` or `make build`
- **Run CLI (TUI Mode)**: `python -m mini_opencode <target_directory>`
- **Run Dev Server (single-agent)**: `make dev` (starts LangGraph development server for visualization & debugging)
- **Run Dev Server (workflow)**: `make dev-workflow` (Plan-Code-Test-Fix DAG mode)
- **Run Dev Server (subagents)**: `make dev-subagents` (Supervisor-Worker mode)
- **Run Tests**: `pytest` (runs 45 test files across `tests/` and `evaluation/tests/`)
- **Lint**: `ruff check src/`
- **Type Check**: `mypy src/`
- **Coverage Report**: `pytest --cov=mini_opencode --cov-report=html`

## 3. Code Style
mini-OpenCode follows strict Python coding standards to ensure reliability and maintainability.

### Conventions
- **Version**: Python 3.12+ required.
- **Type Hints**: Mandatory for all function parameters and return values. Use modern syntax like `T | None` and `list[T]`.
- **Naming**:
  - Files/Functions/Variables: `snake_case`
  - Classes: `PascalCase`
  - Constants: `UPPER_SNAKE_CASE`
- **Formatting**: Google-style docstrings are required for all public modules, classes, and functions.
- **Imports**: Organized as: (1) Standard library, (2) Third-party, (3) Local `mini_opencode` modules.

## 4. Testing
- **Framework**: pytest with pytest-asyncio (auto mode) and pytest-cov.
- **Coverage**: 45 test files across `tests/` and `evaluation/tests/`, covering:
  - Agent controller, coding agent, multi-agent, subagent registry
  - Tool implementations (sandbox, terminal, file ops, grep)
  - Memory system (tiered memory, Mem0 integration, compression, architecture)
  - Model gateway, chat model, multimodal processing
  - Context window management, token tracking
  - Error analyzer, structured output, tool error enhancer
  - Conversation exporter, session manager
  - MCP security and audit logging
  - Skills system, evaluation framework
  - TUI components (chat input, main screen, plan/throbber, terminal, toad blocks)
  - Streaming tool calls, invalid/incomplete tool calls
- **Validation**: Run `pytest` for all tests; use LangGraph Studio (`make dev` / `make dev-subagents`) for tracing.
- **Test Reports**: HTML coverage reports via `pytest --cov-report=html`

## 5. Security
- **Credential Management**: API keys and sensitive tokens must be stored in a `.env` file or environment variables, never hardcoded.
- **Path Safety**: Tools (like `read`, `write`, `edit`) strictly validate that paths are absolute to prevent accidental operations outside the intended project context.
- **Tool Execution**: The `bash` tool executes shell commands; agents should exercise caution and avoid destructive operations unless explicitly requested.
- **MCP Security Governance**:
  - **Audit Logging**: All MCP tool calls are logged with timestamps, parameters, and results to `.logs/mcp_audit/`
  - **Permission Control**: Configurable allowlist/denylist for MCP tools and servers
  - **Security Validation**: Input sanitization and output validation for all MCP interactions
  - **Compliance**: Detailed documentation in `docs/MCP_SECURITY_GOVERNANCE.md` and `docs/MCP_SECURITY_QUICK_REF.md`
- **Sandbox Isolation**: Docker containers provide resource limits and network isolation for untrusted code execution

## 6. Configuration
- **Application Config**: Managed via `config.yaml` (see `config.example.yaml` for a template). This file controls:
  - Model selection and gateway (LiteLLM Router with capability routing, load balancing, failover)
  - Agent modes mapping (coding, debugger, tester, manager) → primary/fallback models
  - Model profiles (add/remove/switch from TUI via `AddModelScreen`)
  - Tool activation, MCP server integrations
  - Memory settings (tiered vs flat, decay, importance)
  - Sandbox configuration (Docker image, resource limits, network isolation)
  - Workflow settings (max fix iterations, timeout)
  - Session auto-resume
- **Config Writer** (`config/config_writer.py`): Safe YAML writing for model profiles and agent mode persistence
- **Environment**: `.env` file handles API keys for LLM providers, web tools (Tavily, Firecrawl), and Mem0 memory service (OpenAI API key).
- **Agent State**: Persistent state is managed through LangGraph checkpointers (SqliteSaver), allowing session resumption.

## 7. Key Services

### Context Window Management (`services/context_window/`)
- **TokenCounter**: tiktoken-based token counting
- **ContextBudgetManager**: Tracks context usage, triggers compression when threshold exceeded
- **SlidingWindowManager**: Sliding window over conversation history

### Token Tracker (`services/token_tracker.py`)
- Session-level token and cost tracking with per-model pricing
- Context window usage warnings

### Error Analyzer (`services/error_analyzer/`)
- **ErrorClassifier**: Pattern-based error classification (syntax, runtime, import, test, etc.)
- **SelfHealingRetryLoop**: Automatic retry with fix suggestions on tool failures

### Conversation Exporter (`services/conversation_exporter.py`)
- Export conversation history to Markdown or JSON format
- Supports file output via `/export` slash command

### Structured Output (`services/structured_output/`)
- **StructuredOutputEngine**: JSON Schema constraint enforcement with auto-repair via `json-repair`
- **SchemaAdapter**: Schema conversion utilities

### Multimodal Processor (`services/multimodal/`)
- **ImageProcessor**: Image loading, resizing, base64 encoding
- **MultiModalProcessor**: Builds content blocks for VLM (Vision-Language Model) requests
- Automatic VLM detection based on model capabilities

### Session & History Management
- **SessionManager** (`services/session_manager.py`): SQLite checkpointer lifecycle (create/save/load/list/delete)
- **SessionHistoryReader** (`services/session_history.py`): Read-only access to SqliteSaver checkpoint data
- **HistoryManager** (`services/history_manager.py`): JSON message archives with pre-compression snapshots

### Shell Service (`services/shell/`)
- Cross-platform shell abstraction (`posix_shell.py` + `windows_shell.py`)
- Shared singleton instance for consistent terminal state

### Log Query (`services/log_query.py`)
- Structured log querying from the TUI via `/logs` command
- Keyword search, level filtering, file-level filtering

## 8. Prompt Templates (`prompts/`)
- Jinja2-based template engine (`template.py`) with `apply_prompt_template()`
- Templates: `coding_agent.md`, `subagents_supervisor.md`, `workflow_planner.md`, `workflow_coder.md`, `workflow_debugger.md`, `workflow_tester.md`, `workflow_explore.md`, `workflow_aggregator.md`
- String constants in `prompts.py` (SUMMARY_TEMPLATE, etc.)

## 9. Evaluation Framework (`evaluation/`)
Standalone evaluation system separate from the main agent codebase:
- **Datasets**: SWE-bench, PRDBench, OctoCodingBench adapters
- **Judges**: Multiple evaluation strategies (LLM-as-judge, heuristic, composite)
- **Agent Bridge**: Connects the mini-OpenCode agent to evaluation harnesses
- **Report Generator**: Produces evaluation reports with metrics
- **LangSmith Integration**: Optional LangSmith dataset sync and experiment tracking
