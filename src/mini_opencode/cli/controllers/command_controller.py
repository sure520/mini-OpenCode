from typing import Any

from langchain_core.messages import AIMessage
from textual.app import App

from mini_opencode import project
from mini_opencode.cli.components.toad import ToadConversation
from mini_opencode.models.ids import SessionId
from mini_opencode.services.session_history import SessionHistoryReader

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
        "/mcp-reload",
        "/workflow",
        "/memory",
        "/sandbox",
    ]

    COMMAND_DESCRIPTIONS: dict[str, str] = {
        "/clear": "Clear the current session",
        "/new": "Start a new session",
        "/resume": "List or resume previous sessions",
        "/exit": "Exit the application",
        "/quit": "Exit the application",
        "/mcp-reload": "Reload MCP tools",
        "/workflow": "Toggle workflow mode (on|off|status)",
        "/memory": "Show memory stats or clear (stats|clear)",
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
        elif cmd == "/mcp-reload":
            self.app.run_worker(self.handle_mcp_reload_command())
        elif cmd == "/workflow":
            self.handle_workflow_command(args)
        elif cmd == "/memory":
            self.app.run_worker(self.handle_memory_command(args))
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

    # ==================== Existing ====================

    async def action_quit(self) -> None:
        """Save history, clean up resources, and exit the application."""
        await self.agent_controller.save_current_history()
        # Full cleanup: MCP connections, sandbox, config watcher, shell
        await self.agent_controller.cleanup()
        self.app.exit()
