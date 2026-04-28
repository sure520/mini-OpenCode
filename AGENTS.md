# Architecture Overview: mini-OpenCode

This document provides a high-level overview of the mini-OpenCode architecture, development practices, and project structure to assist developers and AI agents in understanding and contributing to the codebase.

## 1. Project Overview
mini-OpenCode is a lightweight, experimental AI Coding Agent inspired by Deer-Code and OpenCode. It leverages **LangGraph** to implement a stateful, iterative reasoning loop for code development.

### Core Architecture
- **State Management**: Uses `CodingAgentState` (extending LangGraph's `MessagesState`) to track conversation history, a persistent list of `todos`, and memory context. Extended `MultiAgentState` supports multi-agent coordination with subtask management.
- **Agent Logic**: The core agent is defined in `src/mini_opencode/agents/coding_agent.py`, using `create_agent` from LangGraph.
- **Multi-Agent System**: Manager-Worker collaboration pattern (`src/mini_opencode/agents/workers/`) with specialized agents:
  - **Manager Agent**: Task decomposition, topological sorting, result aggregation
  - **Coder Worker**: Code generation focused on write/edit operations
  - **Debugger Worker**: Error analysis and fix generation
  - **Tester Worker**: Test execution and validation
- **DAG Workflow**: Automated "Plan-Code-Test-Fix" loop (`src/mini_opencode/agents/workflow.py`) with conditional transitions and up to 3 iteration cycles for self-healing code generation.
- **Tiered Memory Layer**: Three-layer memory architecture (`src/mini_opencode/services/memory/`):
  - **Short-term Memory**: Current session messages (capacity: 100)
  - **Working Memory**: Task context (24h expiry, capacity: 10)
  - **Long-term Memory**: Integrated **Mem0** for permanent storage with time decay and importance scoring
- **Sandbox Execution**: Docker container isolation (`src/mini_opencode/tools/sandbox/`) for safe command execution with resource limits and network isolation.
- **Dual Interface Layer**:
  - **TUI**: Terminal-based interface built with **Textual** (`src/mini_opencode/cli/`)
  - **Web**: FastAPI backend + Next.js frontend with **CopilotKit** integration (`src/mini_opencode/server/`)
- **Tooling System**: A modular toolset in `src/mini_opencode/tools/` covering file I/O, filesystem navigation, shell execution, sandbox, and web research.
- **Skills System**: A dynamic system (`src/mini_opencode/skills/`) that loads specialized instructions and resources from the `skills/` directory to enhance agent capabilities.
- **MCP Security Governance**: Comprehensive MCP server management with audit logging, permission control, and security validation (`src/mini_opencode/tools/mcp/`).

### UI Components

#### TUI Components (Textual)
The TUI layer includes several key components:
- **TerminalView**: Displays terminal output with mouse selection support (click and drag to select content)
- **ResizeGrip**: A draggable handle for resizing the terminal area vertically (hover to show, drag to resize)
- **ChatView**: Chat interface for interacting with the AI agent
- **EditorTabs**: Tab-based code editor
- **TodoListView**: Task management view

#### Web Components (React + CopilotKit)
The web frontend (`frontend/`) provides:
- **Chat Interface**: CopilotKit-powered conversational UI with real-time streaming
- **Monaco Editor**: VS Code-quality code editing with syntax highlighting and file tabs
- **xterm.js Terminal**: Real-time terminal I/O via WebSocket connection
- **Workflow Panel**: Visual DAG progress tracker for multi-agent task execution
- **Todo Manager**: Interactive task list for tracking complex workflows

### Task Cancellation Architecture
The application implements a robust task cancellation mechanism:

- **Cancellation Flag**: `AgentController._cancelled` flag is checked at multiple points during agent execution
- **Worker Management**: Textual `Worker` objects are used to run agent tasks asynchronously, with proper cancellation handling
- **State Propagation**: `is_generating` state flows through: `App` → `ChatView` → `ChatInput` → Button UI
- **Immediate Response**: `asyncio.sleep(0)` is used in tight loops to allow immediate cancellation detection
- **Graceful Shutdown**: All message processing methods check the cancellation flag and return early when cancelled

## 2. Build & Commands
The project uses **uv** as its primary package manager.

### Development Commands
- **Install Dependencies**: `uv sync` or `make install`
- **Build Package**: `uv build`
- **Run CLI (TUI Mode)**: `python -m mini_opencode <target_directory>`
- **Run Dev Server**: `make dev` (starts LangGraph development server for visualization and debugging)
- **Run API Server**: `make api` (starts FastAPI backend for web mode)
- **Run Web Frontend**: `make web` (starts Next.js development server)
- **Run Tests**: `pytest` or `make test` (runs 167+ unit tests)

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
- **Framework**: pytest is configured with pytest-asyncio and pytest-cov for comprehensive testing.
- **Coverage**: 167+ unit tests covering core modules including:
  - Agent logic and workflow orchestration
  - API endpoints (files, memory, sessions, status, AG-UI protocol)
  - Tool implementations (sandbox, terminal, file operations)
  - Memory system (tiered memory, decay algorithms)
  - Multi-agent coordination and worker agents
  - MCP security and audit logging
- **Validation**: Developers can run tests with `pytest` and use LangGraph Studio (`make dev`) for tracing and debugging agent logic.
- **Test Reports**: HTML coverage reports available via `pytest --cov-report=html`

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
- **Application Config**: Managed via `config.yaml` (see `config.example.yaml` for a template). This file controls model selection (DeepSeek, Doubao, Kimi), tool activation, MCP server integrations, memory settings, and sandbox configuration.
- **Environment**: `.env` file handles API keys for LLM providers, web tools (Tavily, Firecrawl), and Mem0 memory service (OpenAI API key).
- **Agent State**: Persistent state is managed through LangGraph checkpointers, allowing session resumption.
- **Memory Configuration**: Tiered memory system can be configured via `config.yaml`:
  - Enable/disable memory layers
  - Configure time decay half-life (default: 30 days)
  - Set importance scoring weights
  - Customize vector store settings for Mem0
- **Sandbox Configuration**: Docker sandbox can be configured via `config.yaml`:
  - Enable/disable sandbox execution
  - Set resource limits (CPU, memory, disk, pids)
  - Configure network isolation mode
  - Specify custom Docker image

## 7. Web Architecture
- **FastAPI Backend**: RESTful API server (`src/mini_opencode/server/`) providing endpoints for agent interaction, file operations, memory management, session control, and terminal I/O.
- **AG-UI Protocol**: Server-Sent Events (SSE) streaming implementation for real-time agent responses, compatible with CopilotKit frontend.
- **Next.js Frontend**: Modern web application (`frontend/`) with React components for chat, code editing (Monaco), terminal (xterm.js), task management, and workflow visualization.
- **WebSocket Support**: Real-time terminal I/O and streaming communication between frontend and backend.
- **API Proxy**: Next.js configured with API rewrites to proxy requests to FastAPI backend during development.
