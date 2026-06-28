from pathlib import Path
from typing import Any

from textual.app import App

from mini_opencode import project
from mini_opencode.cli.components.toad import ToadConversation
from mini_opencode.config import get_config_section
from mini_opencode.config.config_writer import list_model_profiles
from mini_opencode.models.ids import SessionId
from mini_opencode.services.conversation_exporter import ConversationExporter
from mini_opencode.services.log_query import LogQueryService
from mini_opencode.services.session_history import SessionHistoryReader
from mini_opencode.skills import load_skills, validate_skills
from mini_opencode.skills.dependency_checker import get_load_order

from .agent_controller import AgentController


class CommandController:
    """Controller for handling slash commands.

    All output is routed through ToadConversation's block system.
    """

    SLASH_COMMANDS = [
        "/clear",
        "/new",
        "/resume",
        "/exit",
        "/quit",
        "/export",
        "/logs",
        "/mcp-reload",
        "/mcp-status",
        "/skills",
        "/workflow",
        "/memory",
        "/model",
        "/sandbox",
    ]

    COMMAND_DESCRIPTIONS: dict[str, str] = {
        "/clear": "Clear the current session",
        "/new": "Start a new session",
        "/resume": "List or resume previous sessions",
        "/exit": "Exit the application",
        "/quit": "Exit the application",
        "/export": "Export conversation to Markdown or JSON (/export [md|json])",
        "/logs": "Query structured logs (/logs [keyword] [--level L] [--file F])",
        "/mcp-reload": "Reload MCP tools",
        "/mcp-status": "Show MCP server status",
        "/skills": "Show loaded skills with versions and dependencies",
        "/workflow": "Toggle workflow mode (on|off|status)",
        "/memory": "Show memory stats or clear (stats|clear)",
        "/model": "List or switch chat model (/model [name])",
        "/sandbox": "Show sandbox status",
    }

    def __init__(self, app: "App[Any]", agent_controller: AgentController):
        self.app = app
        self.agent_controller = agent_controller

    def _conv(self) -> ToadConversation:
        return self.app.query_one("#toad-conversation", ToadConversation)

    def handle_slash_command(self, command_line: str) -> None:
        """Parse and execute a slash command."""
        parts = command_line.split()
        cmd = parts[0].lower()
        args = parts[1:]

        if cmd == "/clear":
            self.app.run_worker(self.handle_clear_command())
        elif cmd == "/new":
            self.app.run_worker(self.handle_new_command())
        elif cmd == "/resume":
            self.handle_resume_command(args)
        elif cmd == "/exit" or cmd == "/quit":
            self.app.run_worker(self.action_quit())
        elif cmd == "/export":
            self.app.run_worker(self.handle_export_command(args))
        elif cmd == "/logs":
            self.handle_logs_command(args)
        elif cmd == "/mcp-reload":
            self.app.run_worker(self.handle_mcp_reload_command())
        elif cmd == "/mcp-status":
            self.agent_controller.show_mcp_status()
        elif cmd == "/skills":
            self.handle_skills_command(args)
        elif cmd == "/workflow":
            self.handle_workflow_command(args)
        elif cmd == "/memory":
            self.app.run_worker(self.handle_memory_command(args))
        elif cmd == "/model":
            self.handle_model_command(args)
        elif cmd == "/sandbox":
            self.handle_sandbox_command(args)
        else:
            self._conv().add_shell_result(f"Unknown command: {cmd}")

    async def handle_clear_command(self) -> None:
        """Clear the current session and reset the agent."""
        await self.agent_controller.save_current_history()
        self.agent_controller.clear_session()
        self._conv().add_agent_response(
            "Hello! I'm mini-OpenCode. How can I help you?"
        )
        if hasattr(self.app, "focus_input"):
            self.app.focus_input()

    async def handle_new_command(self) -> None:
        """Start a new session."""
        await self.agent_controller.save_current_history()
        self.agent_controller.clear_session()
        self._conv().add_agent_response(
            "New session started. How can I help you?"
        )
        if hasattr(self.app, "focus_input"):
            self.app.focus_input()

    def handle_resume_command(self, args: list[str]) -> None:
        """List sessions or resume a specific session.

        Reads thread entries from the SqliteSaver checkpointer (not the
        legacy HistoryManager JSON files).
        """
        reader = SessionHistoryReader(self.agent_controller.session_manager.checkpointer)
        entries = reader.list_threads()
        conv = self._conv()

        if not args:
            conv.add_shell_result("Available sessions:")
            if not entries:
                conv.add_shell_result("  No sessions found.")
            else:
                for i, s in enumerate(entries):
                    conv.add_shell_result(
                        f"  [{i}] {s.thread_id} - {s.preview} ({s.created_at})"
                    )
                conv.add_shell_result("Use /resume <index> to load a session.")
            return

        try:
            idx = int(args[0])
            if 0 <= idx < len(entries):
                session_id = str(entries[idx].thread_id)
                self.app.run_worker(self.resume_session(session_id))
            else:
                conv.add_shell_result(f"Invalid session index: {idx}")
        except ValueError:
            session_id = args[0]
            self.app.run_worker(self.resume_session(session_id))

    async def resume_session(self, session_id: SessionId) -> None:
        """Resume a previous session from the SqliteSaver checkpointer."""
        self.agent_controller.is_generating = True
        conv = self._conv()
        try:
            await self.agent_controller.save_current_history()
            reader = SessionHistoryReader(self.agent_controller.session_manager.checkpointer)
            messages = reader.get_messages(session_id)
            if not messages:
                conv.add_shell_result(f"Session {session_id} has no messages.")
                return
            await self.agent_controller.load_session(session_id, messages)
            conv.add_shell_result(f"Resumed session: {session_id}")
        except Exception as e:
            conv.add_shell_result(f"Error resuming session: {e}")
        finally:
            self.agent_controller.is_generating = False
            if hasattr(self.app, "focus_input"):
                self.app.focus_input()

    async def handle_mcp_reload_command(self) -> None:
        """Handle the /mcp-reload command to manually reload MCP tools."""
        await self.agent_controller.reload_mcp_tools()

    # ==================== Export ====================

    async def handle_export_command(self, args: list[str]) -> None:
        """Handle /export [md|json] command.

        Exports the current conversation to a Markdown or JSON file
        in the project's ``exports/`` directory.
        """
        conv = self._conv()
        fmt = args[0].lower() if args else "md"
        if fmt not in ("md", "json"):
            conv.add_shell_result("Usage: /export [md|json]")
            return

        agent = self.agent_controller._coding_agent
        session_mgr = self.agent_controller.session_manager
        if not agent:
            conv.add_shell_result("Agent not initialized.")
            return

        # Fetch messages from the checkpointer state
        try:
            state = await agent.aget_state(session_mgr.session.config)
            messages = (
                state.values.get("messages", [])
                if state and hasattr(state, "values")
                else []
            )
        except Exception as e:
            conv.add_shell_result(f"Failed to read messages: {e}")
            return

        if not messages:
            conv.add_shell_result("No messages to export.")
            return

        # Export
        exporter = ConversationExporter()
        proj_root = Path(project.root_dir)

        if fmt == "json":
            content = exporter.to_json(
                messages,
                session_id=session_mgr.session_id,
                title=session_mgr.session.title,
            )
        else:
            content = exporter.to_markdown(
                messages,
                session_title=session_mgr.session.title,
            )

        try:
            filepath = exporter.export_to_file(
                content, fmt, proj_root, session_mgr.session_id,
            )
            conv.add_shell_result(f"Conversation exported to: {filepath}")
        except Exception as e:
            conv.add_shell_result(f"Export failed: {e}")

    # ==================== Logs ====================

    def handle_logs_command(self, args: list[str]) -> None:
        """Handle /logs [keyword] [--level L] [--file F] [--list] command.

        Query structured JSON log files from the project's log directory.
        """
        conv = self._conv()

        # Parse arguments
        keyword: str | None = None
        level: str | None = None
        log_file: str | None = None
        list_mode = False

        i = 0
        while i < len(args):
            if args[i] == "--level" and i + 1 < len(args):
                level = args[i + 1].upper()
                i += 2
            elif args[i] == "--file" and i + 1 < len(args):
                log_file = args[i + 1]
                i += 2
            elif args[i] == "--list":
                list_mode = True
                i += 1
            elif not args[i].startswith("--"):
                keyword = args[i]
                i += 1
            else:
                i += 1

        # Determine log directory
        from mini_opencode.logging_config import LOG_DIR, _current_project_slug
        slug = _current_project_slug
        log_dir = LOG_DIR / slug if slug else LOG_DIR

        service = LogQueryService(log_dir)

        if list_mode:
            files = service.list_files()
            if not files:
                conv.add_shell_result(f"No log files found in {log_dir}")
                return
            conv.add_shell_result(f"Log files in {log_dir}:")
            for f in files:
                conv.add_shell_result(
                    f"  {f['name']}  ({f['size_kb']} KB, {f['line_count']} lines, {f['modified']})"
                )
            return

        # Query
        entries = service.query(
            level=level, keyword=keyword, logger_name=None,
            log_file=log_file, limit=30,
        )

        if not entries:
            filters = []
            if keyword:
                filters.append(f"keyword={keyword}")
            if level:
                filters.append(f"level={level}")
            if log_file:
                filters.append(f"file={log_file}")
            conv.add_shell_result(
                "No log entries found"
                + (f" ({', '.join(filters)})" if filters else "")
            )
            return

        conv.add_shell_result(f"Log entries ({len(entries)} results):")
        for entry in entries:
            conv.add_shell_result(f"  {entry.format_compact()}")

    # ==================== New Commands ====================

    def handle_workflow_command(self, args: list[str]) -> None:
        """Handle /workflow [on|off|status] command."""
        conv = self._conv()
        ac = self.agent_controller

        if not args or args[0] == "status":
            conv.add_shell_result(f"Current agent mode: {ac.mode}")
            return

        subcmd = args[0].lower()
        if subcmd == "on":
            if ac.mode == "workflow":
                conv.add_shell_result("Already in workflow mode.")
                return
            result = ac.toggle_mode()
            if result == "workflow":
                conv.add_shell_result("Switched to workflow mode (Plan-Code-Test-Fix).")
            else:
                conv.add_shell_result(result)
        elif subcmd == "off":
            if ac.mode == "single":
                conv.add_shell_result("Already in single-agent mode.")
                return
            result = ac.toggle_mode()
            if result == "single":
                conv.add_shell_result("Switched to single-agent mode.")
            else:
                conv.add_shell_result(result)
        else:
            conv.add_shell_result("Usage: /workflow [on|off|status]")

    async def handle_memory_command(self, args: list[str]) -> None:
        """Handle /memory [stats|clear] command."""
        conv = self._conv()
        ac = self.agent_controller

        subcmd = args[0].lower() if args else "stats"

        if subcmd == "stats":
            if ac.tiered_memory:
                stats = ac.tiered_memory.get_stats()
                conv.add_shell_result("Memory System: Tiered")
                conv.add_shell_result(
                    f"  Short-term: {stats['short_term_count']}"
                    f"/{stats['short_term_capacity']}"
                )
                conv.add_shell_result(
                    f"  Working:    {stats['working_count']}"
                    f"/{stats['working_capacity']}"
                )
                lt_status = "enabled" if stats['long_term_enabled'] else "disabled"
                conv.add_shell_result(f"  Long-term:  {lt_status}")
                conv.add_shell_result(f"  User ID:    {stats['user_id']}")
            elif ac.memory_service:
                status = "enabled" if ac.memory_service.is_enabled else "disabled"
                conv.add_shell_result(f"Memory System: Flat ({status})")
            else:
                conv.add_shell_result("Memory System: Not initialized")
        elif subcmd == "clear":
            if ac.tiered_memory:
                ac.tiered_memory.clear_session()
                conv.add_shell_result("Short-term memory cleared.")
            else:
                conv.add_shell_result("No tiered memory to clear.")
        else:
            conv.add_shell_result("Usage: /memory [stats|clear]")

    def handle_model_command(self, args: list[str]) -> None:
        """Handle /model [name] command — list or switch chat model."""
        conv = self._conv()

        # Show current model + list profiles
        current = get_config_section(["models", "chat_model"]) or {}
        current_model = current.get("model", "(none)")
        current_type = current.get("type", "")
        conv.add_shell_result(f"Current model: {current_type}:{current_model}")

        profiles = list_model_profiles()
        if not profiles:
            conv.add_shell_result("No model profiles configured.")
            return

        if not args:
            # List available profiles
            conv.add_shell_result(f"Available profiles ({len(profiles)}):")
            for p in profiles:
                marker = " *" if p.get("model") == current_model else ""
                conv.add_shell_result(
                    f"  {p.get('name', '?')}{marker}  ({p.get('type', '')}:{p.get('model', '')})"
                )
            conv.add_shell_result("Use /model <name> to switch.")
            return

        # Switch to the named profile
        name = " ".join(args)
        result = self.agent_controller.switch_chat_model(name)
        if result == name:
            activated = next(
                (p for p in profiles if p.get("name") == name), {}
            )
            model_id = activated.get("model", name)
            conv.add_shell_result(f"Switched to: {name} ({model_id})")
        else:
            conv.add_shell_result(result)

    def handle_sandbox_command(self, args: list[str]) -> None:
        """Handle /sandbox [status] command."""
        conv = self._conv()
        ac = self.agent_controller

        if ac.sandbox_manager:
            stats = ac.sandbox_manager.get_stats()
            conv.add_shell_result("Sandbox Status:")
            conv.add_shell_result(f"  Enabled:   {stats['enabled']}")
            conv.add_shell_result(f"  Provider:  {stats['provider']}")
            conv.add_shell_result(f"  Image:     {stats['image']}")
            conv.add_shell_result(f"  Timeout:   {stats['timeout']}s")
            conv.add_shell_result(f"  Network:   {stats['network_mode']}")
            sandbox_id = stats.get('current_sandbox')
            conv.add_shell_result(
                f"  Container: {sandbox_id or '(none active)'}"
            )
        else:
            conv.add_shell_result("Sandbox: not configured")

    # ==================== Skills ====================

    def handle_skills_command(self, args: list[str]) -> None:
        """Handle /skills command — list loaded skills with version and dependency info."""
        conv = self._conv()
        skills_dir = Path(project.root_dir) / "skills"

        skills = load_skills(skills_dir)
        if not skills:
            conv.add_shell_result(
                f"No skills found in {skills_dir}"
            )
            return

        # Validate dependencies
        report = validate_skills(skills)
        load_order = get_load_order(skills)

        conv.add_shell_result(
            f"Skills ({len(skills)} loaded from {skills_dir}):"
        )
        for skill in skills:
            version_tag = f" v{skill.version}" if skill.version else ""
            deps_tag = ""
            if skill.dependencies:
                deps_tag = f"  deps=[{', '.join(skill.dependencies)}]"
            conv.add_shell_result(
                f"  {skill.name}{version_tag}{deps_tag}"
            )
            if skill.description:
                # Truncate long descriptions for display
                desc = skill.description
                if len(desc) > 80:
                    desc = desc[:77] + "..."
                conv.add_shell_result(f"    {desc}")

        # Show load order
        conv.add_shell_result(
            f"Load order: {' → '.join(load_order)}"
        )

        # Show dependency validation report
        if not report.valid:
            conv.add_shell_result(report.format_report())

    # ==================== Existing ====================

    async def action_quit(self) -> None:
        """Save history, clean up resources, and exit the application."""
        await self.agent_controller.save_current_history()
        # Full cleanup: MCP connections, sandbox, config watcher, shell
        await self.agent_controller.cleanup()
        self.app.exit()
