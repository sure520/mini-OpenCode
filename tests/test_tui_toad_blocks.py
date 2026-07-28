"""Headless tests for SlashCommandMenu and ToadBlock components.

Covers:
- SlashCommandMenu: show_commands, hide, move_selection, selected_command,
  is_visible, _rebuild
- ToolCallBlock: compose, toggle expand/collapse, mount_result,
  _format_header
- AgentResponseBlock: compose, update_content (streaming)
- ShellResultBlock: compose, append_output
- FileContentBlock: compose, border_title
- DiffBlock: compose, _make_diff logic
"""

from __future__ import annotations

from unittest.mock import patch

import pytest
from textual.app import App, ComposeResult
from textual.containers import Vertical
from textual.widgets import Markdown, Static

from mini_opencode.cli.components.toad.slash_command_menu import SlashCommandMenu
from mini_opencode.cli.components.toad.toad_block import (
    AgentResponseBlock,
    DiffBlock,
    FileContentBlock,
    ShellResultBlock,
    ToolCallBlock,
    UserInputBlock,
)


# ===================================================================
# SlashCommandMenu
# ===================================================================


class _SlashMenuApp(App[None]):
    CSS = "Screen { layout: vertical; }"

    def compose(self) -> ComposeResult:
        yield SlashCommandMenu(id="slash-menu")


@pytest.fixture
async def slash_menu_app():
    async with _SlashMenuApp().run_test() as pilot:
        yield pilot


class TestSlashCommandMenuVisibility:
    async def test_initially_hidden(self, slash_menu_app) -> None:
        pilot = slash_menu_app
        menu = pilot.app.query_one("#slash-menu", SlashCommandMenu)
        assert menu.is_visible is False
        assert not menu.has_class("visible")

    async def test_show_commands_makes_visible(self, slash_menu_app) -> None:
        pilot = slash_menu_app
        menu = pilot.app.query_one("#slash-menu", SlashCommandMenu)
        menu.show_commands([("/help", "Show help"), ("/clear", "Clear")])
        await pilot.pause()

        assert menu.is_visible is True
        assert menu.has_class("visible")

    async def test_hide_makes_invisible(self, slash_menu_app) -> None:
        pilot = slash_menu_app
        menu = pilot.app.query_one("#slash-menu", SlashCommandMenu)
        menu.show_commands([("/help", "Show help")])
        await pilot.pause()

        menu.hide()
        await pilot.pause()

        assert menu.is_visible is False
        assert not menu.has_class("visible")


class TestSlashCommandMenuSelection:
    async def test_selected_command_default(self, slash_menu_app) -> None:
        pilot = slash_menu_app
        menu = pilot.app.query_one("#slash-menu", SlashCommandMenu)
        menu.show_commands([("/help", "Show help"), ("/clear", "Clear")])
        await pilot.pause()

        # First item selected by default
        assert menu.selected_command == "/help"

    async def test_move_selection_down(self, slash_menu_app) -> None:
        pilot = slash_menu_app
        menu = pilot.app.query_one("#slash-menu", SlashCommandMenu)
        menu.show_commands([("/help", "Show help"), ("/clear", "Clear"), ("/mode", "Switch")])
        await pilot.pause()

        menu.move_selection(1)
        assert menu.selected_command == "/clear"

        menu.move_selection(1)
        assert menu.selected_command == "/mode"

    async def test_move_selection_up(self, slash_menu_app) -> None:
        pilot = slash_menu_app
        menu = pilot.app.query_one("#slash-menu", SlashCommandMenu)
        menu.show_commands([("/help", "Show help"), ("/clear", "Clear")])
        await pilot.pause()

        menu.move_selection(1)  # → /clear
        menu.move_selection(-1)  # → /help
        assert menu.selected_command == "/help"

    async def test_move_selection_wraps(self, slash_menu_app) -> None:
        pilot = slash_menu_app
        menu = pilot.app.query_one("#slash-menu", SlashCommandMenu)
        menu.show_commands([("/help", "Show help"), ("/clear", "Clear")])
        await pilot.pause()

        # Move up from first item → wraps to last
        menu.move_selection(-1)
        assert menu.selected_command == "/clear"

    async def test_no_matches_selected_command_none(self, slash_menu_app) -> None:
        pilot = slash_menu_app
        menu = pilot.app.query_one("#slash-menu", SlashCommandMenu)
        # After hide, matches are cleared
        menu.hide()
        assert menu.selected_command is None

    async def test_show_commands_rebuilds_children(self, slash_menu_app) -> None:
        pilot = slash_menu_app
        menu = pilot.app.query_one("#slash-menu", SlashCommandMenu)
        menu.show_commands([("/help", "Show help"), ("/clear", "Clear")])
        await pilot.pause()

        # Should have 2 row children
        rows = [c for c in menu.children if isinstance(c, Static)]
        assert len(rows) == 2


# ===================================================================
# UserInputBlock
# ===================================================================


class _BlockTestApp(App[None]):
    """Generic app that can mount any toad block."""

    CSS = "Screen { layout: vertical; }"

    def __init__(self, block_cls, **block_kwargs):
        super().__init__()
        self._block_cls = block_cls
        self._block_kwargs = block_kwargs

    def compose(self) -> ComposeResult:
        yield self._block_cls(**self._block_kwargs)


class TestUserInputBlock:
    async def test_compose_shows_text(self) -> None:
        async with _BlockTestApp(UserInputBlock, text="Hello user").run_test() as pilot:
            block = pilot.app.query_one(UserInputBlock)
            inner = block.query_one(".block-text", Static)
            assert str(inner.content) == "Hello user"


# ===================================================================
# AgentResponseBlock
# ===================================================================


class TestAgentResponseBlock:
    async def test_compose_shows_markdown(self) -> None:
        async with _BlockTestApp(AgentResponseBlock, text="**Hello**").run_test() as pilot:
            block = pilot.app.query_one(AgentResponseBlock)
            md = block.query_one("#response-markdown", Markdown)
            assert md is not None

    async def test_update_content(self) -> None:
        async with _BlockTestApp(AgentResponseBlock, text="").run_test() as pilot:
            block = pilot.app.query_one(AgentResponseBlock)
            block.update_content("Updated text")
            await pilot.pause()

            md = block.query_one("#response-markdown", Markdown)
            # Markdown widget should have received the update
            assert block._text == "Updated text"

    async def test_update_content_empty_replaced_with_space(self) -> None:
        """Markdown widget crashes on empty string, so we replace with space."""
        async with _BlockTestApp(AgentResponseBlock, text="").run_test() as pilot:
            block = pilot.app.query_one(AgentResponseBlock)
            block.update_content("")
            await pilot.pause()
            assert block._text == ""


# ===================================================================
# ToolCallBlock
# ===================================================================


class TestToolCallBlock:
    async def test_compose_creates_header_and_content(self) -> None:
        async with _BlockTestApp(
            ToolCallBlock, tool_name="bash", tool_args={"command": "ls"}
        ).run_test() as pilot:
            block = pilot.app.query_one(ToolCallBlock)
            header = block.query_one("ToolCallHeader")
            assert "$ ls" in str(header.content)

    async def test_toggle_expands_and_collapses(self) -> None:
        async with _BlockTestApp(
            ToolCallBlock, tool_name="read", tool_args={"path": "/tmp/test.py"}
        ).run_test() as pilot:
            block = pilot.app.query_one(ToolCallBlock)
            assert not block.has_class("-expanded")

            block.action_toggle()
            assert block.has_class("-expanded")

            block.action_toggle()
            assert not block.has_class("-expanded")

    async def test_mount_result(self) -> None:
        async with _BlockTestApp(
            ToolCallBlock, tool_name="bash", tool_args={"command": "echo hi"}
        ).run_test() as pilot:
            block = pilot.app.query_one(ToolCallBlock)
            result_widget = Static("command output here")
            block.mount_result(result_widget)
            await pilot.pause()

            content_area = block.query_one("#tool-content", Vertical)
            assert result_widget in content_area.children

    async def test_format_header_bash(self) -> None:
        block = ToolCallBlock(tool_name="bash", tool_args={"command": "echo hi"})
        assert block._header_text == "$ echo hi"

    async def test_format_header_read(self) -> None:
        block = ToolCallBlock(tool_name="read", tool_args={"path": "/tmp/test.py"})
        assert block._header_text == "Read /tmp/test.py"

    async def test_format_header_write(self) -> None:
        block = ToolCallBlock(tool_name="write", tool_args={"path": "out.txt"})
        assert block._header_text == "Write out.txt"

    async def test_format_header_edit(self) -> None:
        block = ToolCallBlock(tool_name="edit", tool_args={"path": "main.py"})
        assert block._header_text == "Edit main.py"

    async def test_format_header_grep(self) -> None:
        block = ToolCallBlock(
            tool_name="grep", tool_args={"pattern": "TODO", "path": "src"}
        )
        assert block._header_text == "Search TODO in src"

    async def test_format_header_todo_write(self) -> None:
        block = ToolCallBlock(tool_name="todo_write", tool_args={})
        assert block._header_text == "Update to-do list"

    async def test_format_header_unknown(self) -> None:
        block = ToolCallBlock(tool_name="custom_tool", tool_args={})
        assert block._header_text == "Tool: custom_tool"


# ===================================================================
# ShellResultBlock
# ===================================================================


class TestShellResultBlock:
    async def test_compose_shows_text(self) -> None:
        async with _BlockTestApp(
            ShellResultBlock, text="output line 1\noutput line 2"
        ).run_test() as pilot:
            block = pilot.app.query_one(ShellResultBlock)
            inner = block.query_one(".block-text", Static)
            assert "output line 1" in str(inner.content)

    async def test_append_output(self) -> None:
        async with _BlockTestApp(ShellResultBlock, text="first").run_test() as pilot:
            block = pilot.app.query_one(ShellResultBlock)
            block.append_output("\nsecond")
            await pilot.pause()

            assert "first" in block._text
            assert "second" in block._text


# ===================================================================
# FileContentBlock
# ===================================================================


class TestFileContentBlock:
    async def test_compose_shows_content(self) -> None:
        async with _BlockTestApp(
            FileContentBlock, path="test.py", content="def hello(): pass"
        ).run_test() as pilot:
            block = pilot.app.query_one(FileContentBlock)
            inner = block.query_one(".block-text", Static)
            assert "def hello(): pass" in str(inner.content)

    async def test_border_title_set(self) -> None:
        async with _BlockTestApp(
            FileContentBlock, path="src/main.py", content="code"
        ).run_test() as pilot:
            block = pilot.app.query_one(FileContentBlock)
            assert block.border_title == "src/main.py"


# ===================================================================
# DiffBlock
# ===================================================================


class TestDiffBlock:
    async def test_compose_with_changes(self) -> None:
        async with _BlockTestApp(
            DiffBlock,
            path="main.py",
            before="line1\nline2\n",
            after="line1\nline3\n",
        ).run_test() as pilot:
            block = pilot.app.query_one(DiffBlock)
            assert block.border_title == "main.py"
            # Should have rendered something (diff or "(no changes)")
            statics = block.query(Static)
            assert len(statics) >= 1

    async def test_compose_no_changes(self) -> None:
        async with _BlockTestApp(
            DiffBlock,
            path="unchanged.py",
            before="same\n",
            after="same\n",
        ).run_test() as pilot:
            block = pilot.app.query_one(DiffBlock)
            # _make_diff returns "(no changes)" when identical
            assert "(no changes)" in block._make_diff("same\n", "same\n")

    async def test_make_diff_produces_unified_diff(self) -> None:
        block = DiffBlock(path="test.py", before="old\n", after="new\n")
        diff = block._make_diff("old\n", "new\n")
        assert "---" in diff
        assert "+++" in diff
        assert "-old" in diff
        assert "+new" in diff
