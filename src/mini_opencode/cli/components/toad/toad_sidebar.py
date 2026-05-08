"""Toad-style collapsible sidebar.

Contains collapsible panels (Plan, Files) that can be shown/hidden
with Ctrl+B.  Inspired by Toad's SideBar widget.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.message import Message
from textual.widget import Widget
from textual.widgets import Collapsible, DirectoryTree, Tree


class SideBarCollapsible(Collapsible):
    """A collapsible section in the sidebar."""

    BINDING_GROUP_TITLE = "Sidebar"


class SideBar(Vertical):
    """Collapsible sidebar with panels.

    Usage::

        yield SideBar(
            SideBar.Panel("Plan", PlanView()),
            SideBar.Panel("Files", DirectoryTree("."), flex=True),
        )

    Toggle visibility via the app-level CSS class ``-hide-sidebar``.
    """

    BINDING_GROUP_TITLE = "Sidebar"
    BINDINGS = [("escape", "dismiss", "Dismiss sidebar")]

    class Dismiss(Message):
        """Posted when the user dismisses the sidebar."""

    @dataclass(frozen=True)
    class Panel:
        """A panel configuration for the sidebar."""

        title: str
        widget: Widget
        flex: bool = False
        collapsed: bool = False
        id: str | None = None

    DEFAULT_CSS = """
    SideBar {
        width: auto;
        min-width: 28;
        max-width: 50;
        height: 1fr;
        dock: left;
        background: $panel;
        border-right: solid $primary 30%;
        padding: 0 0;
        overflow-y: auto;
    }

    SideBar Collapsible {
        padding: 0 1;
        border: none;
    }

    SideBar Collapsible CollapsibleTitle {
        color: $primary;
        text-style: bold;
        padding: 0 0;
    }
    """

    def __init__(
        self,
        *panels: Panel,
        name: str | None = None,
        id: str | None = None,
        classes: str | None = None,
        disabled: bool = False,
    ) -> None:
        super().__init__(name=name, id=id, classes=classes, disabled=disabled)
        self.panels: list[SideBar.Panel] = [*panels]

    def compose(self) -> ComposeResult:
        for panel in self.panels:
            yield SideBarCollapsible(
                panel.widget,
                title=panel.title,
                collapsed=panel.collapsed,
                id=panel.id,
            )

    def action_dismiss(self) -> None:
        self.post_message(self.Dismiss())

    def on_tree_node_selected(self, event: Tree.NodeSelected) -> None:
        """When a file is selected in the directory tree, insert path into prompt."""
        if event.node.data is not None:
            path = str(event.node.data.path) if hasattr(event.node.data, "path") else str(event.node.data)
            try:
                conv = self.app.query_one("#toad-conversation")
                conv.focus_prompt()
                prompt = conv.query_one("#toad-prompt")
                ta = prompt.query_one("#prompt-textarea")
                ta.insert(f"@{path} ")
            except Exception:
                pass
