# AGENTS.md: mini-OpenCode

Operational guide for developers and AI agents working on this codebase. For the
full architecture tour (call chains, module responsibilities, design rationale),
see `docs/ARCHITECTURE.md`.

## 1. Project Overview

mini-OpenCode is a lightweight, experimental AI Coding Agent inspired by
Deer-Code and OpenCode. It uses **LangGraph** for a stateful, iterative
reasoning loop and a **Textual** TUI (`src/mini_opencode/cli/`) as its sole
interface.

Key facts an agent cannot infer from the directory tree alone:

- **Multi-agent mode** follows the Supervisor-Worker pattern
  (`src/mini_opencode/agents/subagents/`): PLANNER / EXPLORE / CODER / TESTER /
  DEBUGGER workers coordinated by a supervisor. This is the primary
  multi-agent architecture; the DAG workflow mode is deprecated.
- **HITL interrupts**: only the supervisor raises `__interrupt__` via the
  `question` tool (rendered as a `QuestionCard` in the TUI) and resumes with
  `Command(resume=answer)`.
- **Memory layer** (`src/mini_opencode/services/memory/`): provider-based
  `MemoryManager` (file persistence to `MEMORY.md` / `USER.md`, pluggable
  `Mem0Provider` / `LocalMemoryProvider`) is current; `TieredMemoryManager` is
  legacy. Memory content passes injection/exfiltration scanning
  (`scan_memory_content`) before use.
- **Sandbox execution** (`src/mini_opencode/tools/sandbox/`): Docker container
  isolation with resource limits and network isolation for untrusted commands.
- **Skills system** (`src/mini_opencode/skills/`): loads instructions from the
  root `skills/` directory with dependency-aware topological loading.
- **Evaluation framework** (`evaluation/`): standalone module outside
  `src/mini_opencode/` with a strict one-way dependency (evaluation imports the
  agent, never the reverse). Do not integrate evaluation code into the package
  or the TUI.

## 2. Build & Commands

The project uses **uv** as its primary package manager.

- **Install Dependencies**: `uv sync` or `make install`
- **Build Package**: `uv build` or `make build`
- **Run CLI (TUI Mode)**: `python -m mini_opencode <target_directory>`
- **Run Dev Server (single-agent)**: `make dev` (LangGraph development server
  for visualization & debugging)
- **Run Dev Server (subagents)**: `make dev-subagents` (Supervisor-Worker mode)
- **Run Tests**: `pytest` (inventory: `pytest --collect-only -q`)
- **Lint**: `ruff check src/`
- **Type Check**: `mypy src/`
- **Coverage Report**: `pytest --cov=mini_opencode --cov-report=html`

## 3. Code Style

- **Version**: Python 3.12+ required.
- **Type Hints**: Mandatory for all function parameters and return values. Use
  modern syntax like `T | None` and `list[T]`.
- **Naming**:
  - Files/Functions/Variables: `snake_case`
  - Classes: `PascalCase`
  - Constants: `UPPER_SNAKE_CASE`
- **Formatting**: Docstrings follow the canonical comment policy in
  `.qoder/rules/AGENT.md` ("Python 注释与文档规范"): Google style, required only
  for public modules/classes/functions whose behavior is not obvious from the
  name and type hints. Do not add docstrings to every function.
- **Imports**: Organized as: (1) Standard library, (2) Third-party, (3) Local
  `mini_opencode` modules.

## 4. Testing

- **Framework**: pytest with pytest-asyncio (auto mode) and pytest-cov.
- **Layout**: agent/service/tool tests live in `tests/`; evaluation tests live
  in `evaluation/tests/` (both are configured in `pyproject.toml` testpaths).
- **Validation**: run `pytest` for all tests; use LangGraph Studio
  (`make dev` / `make dev-subagents`) for tracing.
- **Test Reports**: HTML coverage reports via `pytest --cov-report=html`.

## 5. Security

- **Credential Management**: API keys and sensitive tokens must be stored in a
  `.env` file or environment variables, never hardcoded.
- **Path Safety**: file tools (`read`, `write`, `edit`) strictly validate that
  paths are absolute to prevent operations outside the intended project.
- **Tool Execution**: the `bash` tool executes shell commands; avoid
  destructive operations unless explicitly requested.
- **MCP Security Governance**: all MCP tool calls are audit-logged to
  `.logs/mcp_audit/` with configurable allowlist/denylist and input/output
  validation. Details in `docs/mcp/MCP_SECURITY_GOVERNANCE.md` and
  `docs/mcp/MCP_SECURITY_QUICK_REF.md`.
- **Sandbox Isolation**: Docker containers provide resource limits and network
  isolation for untrusted code execution.

## 6. Configuration

- **Application Config**: `config.yaml` (copy from `config.example.yaml`).
  Controls model gateway (LiteLLM Router with capability routing, load
  balancing, failover), agent-mode → model mapping, model profiles, tool
  activation, MCP servers, memory settings, sandbox limits, and session
  auto-resume.
- **Config Writer** (`config/config_writer.py`): safe YAML writing for model
  profiles and agent mode persistence — use it instead of editing `config.yaml`
  programmatically.
- **Environment**: `.env` holds API keys for LLM providers, web tools (Tavily,
  Firecrawl), and the Mem0 memory service.
- **Agent State**: persisted through LangGraph checkpointers (SqliteSaver),
  enabling session resumption.
