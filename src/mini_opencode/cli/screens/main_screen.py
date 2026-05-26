"""Main screen with Toad-style layout.

Layout: Sidebar (collapsible, docked left) + Conversation (1fr) + Footer (docked bottom).

The sidebar contains Plan and Files panels.  The conversation area
is a single-column stream of blocks (user input, agent response,
tool calls) with a bottom-anchored prompt input.
"""

from __future__ import annotations

from langchain_core.messages import AIMessage, HumanMessage
from textual import events, on
from textual.app import ComposeResult
from textual.binding import Binding
from textual.screen import Screen
from textual.widgets import DirectoryTree, Footer, Tree

from mini_opencode import project
from mini_opencode.cli.components.toad import (
    PlanView,
    SideBar,
    ToadConversation,
    ToadPrompt,
)
from mini_opencode.cli.components.chat.chat_input import parse_image_paths
from mini_opencode.services.message_processor import MessageProcessingResult


class ProjectDirectoryTree(DirectoryTree):
    """Directory tree scoped to the project root."""

    pass


class MainScreen(Screen):
    """Toad-style main screen: sidebar + conversation."""

    DEFAULT_ID = "main-screen"

    AUTO_FOCUS = "#prompt-textarea"

    BINDINGS = [
        Binding("ctrl+b", "toggle_sidebar", "Sidebar", tooltip="Toggle sidebar"),
    ]

    _sidebar_visible: bool = False

    def compose(self) -> ComposeResult:
        yield SideBar(
            SideBar.Panel("Plan", PlanView(id="plan-view"), collapsed=True),
            SideBar.Panel(
                "Files",
                ProjectDirectoryTree(
                    str(project.root_dir),
                    id="project-directory-tree",
                ),
                flex=True,
            ),
            id="sidebar",
        )
        yield ToadConversation(id="toad-conversation")
        yield Footer()

    def on_mount(self) -> None:
        """Hide sidebar by default (Toad-style)."""
        self._apply_sidebar_visibility()

    def on_key(self, event: events.Key) -> None:
        """Handle ESC to dismiss the help panel when it is visible."""
        if event.key == "escape":
            from textual.widgets import HelpPanel

            try:
                panel = self.query_one(HelpPanel)
                panel.remove()
                event.stop()
                event.prevent_default()
                self.focus_prompt()
            except Exception:
                # No HelpPanel visible – let ESC propagate normally.
                pass

    # ------------------------------------------------------------------
    # Help panel dismiss
    # ------------------------------------------------------------------

    def action_dismiss_help_panel(self) -> None:
        """Close the help panel if it is visible."""
        from textual.widgets import HelpPanel

        try:
            panel = self.query_one(HelpPanel)
            panel.remove()
            self.focus_prompt()
        except Exception:
            pass

    # ------------------------------------------------------------------
    # Sidebar toggle
    # ------------------------------------------------------------------

    def action_toggle_sidebar(self) -> None:
        self._sidebar_visible = not self._sidebar_visible
        self._apply_sidebar_visibility()

    def _apply_sidebar_visibility(self) -> None:
        try:
            sidebar = self.query_one("#sidebar", SideBar)
            if self._sidebar_visible:
                sidebar.remove_class("-hidden")
                sidebar.display = True
            else:
                sidebar.add_class("-hidden")
                sidebar.display = False
        except Exception:
            pass

    @on(SideBar.Dismiss)
    def _on_sidebar_dismiss(self, message: SideBar.Dismiss) -> None:
        message.stop()
        self._sidebar_visible = False
        self._apply_sidebar_visibility()
        self.focus_prompt()

    @on(DirectoryTree.FileSelected, "ProjectDirectoryTree")
    def _on_file_selected(self, event: Tree.NodeSelected) -> None:
        """When a file is selected in the tree, insert path into prompt."""
        if event.node.data is not None:
            try:
                conv = self.query_one("#toad-conversation", ToadConversation)
                conv.focus_prompt()
                prompt = conv.query_one("#toad-prompt", ToadPrompt)
                ta = prompt.query_one("#prompt-textarea")
                path = str(event.node.data.path)
                ta.insert(f"@{path} ")
            except Exception:
                pass

    # ------------------------------------------------------------------
    # Prompt event handlers
    # ------------------------------------------------------------------

    def focus_prompt(self) -> None:
        conv = self.query_one("#toad-conversation", ToadConversation)
        conv.focus_prompt()

    @on(ToadPrompt.Submitted)
    async def _on_user_submitted(
        self, event: ToadPrompt.Submitted
    ) -> None:
        app = self.app
        if app.is_generating:
            return
        user_input = event.text.strip()
        image_paths = event.image_paths
        if not (user_input or image_paths):
            return

        if user_input.startswith("/") and not image_paths:
            app.command_controller.handle_slash_command(user_input)
            return

        # Use unified message processor
        result = await self._process_user_input(user_input, image_paths)
        if result is None:
            return

        app.is_generating = True
        worker = app.run_worker(
            app.agent_controller.handle_user_input(
                result.message,
                model=result.model,
            )
        )
        app._current_worker = worker

    @on(ToadPrompt.StopRequested)
    def _on_stop_requested(self, event: ToadPrompt.StopRequested) -> None:
        app = self.app
        worker = getattr(app, "_current_worker", None)
        if worker and not worker.is_finished:
            app.is_generating = False
            app.agent_controller._cancelled = True
            worker.cancel()
            app._current_worker = None
            conv = self.query_one("#toad-conversation", ToadConversation)
            conv.add_agent_response("**Operation cancelled by user.**")

    async def _process_user_input(
        self, text: str, image_paths: list[str]
    ) -> MessageProcessingResult | None:
        """Process user input using unified message processor.

        Args:
            text: User input text.
            image_paths: List of image file paths.

        Returns:
            MessageProcessingResult or None if processing fails.
        """
        try:
            from mini_opencode.services.message_processor import get_message_processor

            processor = get_message_processor()
            agent_mode = getattr(self.app.agent_controller, '_mode', 'coding')
            return await processor.process_input(
                text=text,
                image_paths=image_paths,
                agent_mode=agent_mode,
            )
        except Exception as e:
            # Fallback to simple message
            from mini_opencode.logging_config import get_agent_logger
            log = get_agent_logger()
            log.error("message_processing_failed", error=str(e))
            return MessageProcessingResult(
                message=HumanMessage(content=text),
                model=None,
                has_images=False,
                model_name="fallback",
            )

    # ------------------------------------------------------------------
    # Generating state passthrough
    # ------------------------------------------------------------------

    def update_generating_state(self, value: bool) -> None:
        try:
            conv = self.query_one("#toad-conversation", ToadConversation)
            conv.is_generating = value
        except Exception:
            pass
