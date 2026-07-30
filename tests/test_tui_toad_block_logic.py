"""Headless Textual tests for toad_block components (formatting + state logic)."""

from __future__ import annotations

from textual.app import App, ComposeResult

from mini_opencode.cli.components.toad.toad_block import (
    AgentResponseBlock,
    DiffBlock,
    ShellResultBlock,
    ToolCallBlock,
)


class _BlockApp(App[None]):
    """Mounts a block passed at construction so query_one children work."""

    def __init__(self, block) -> None:
        super().__init__()
        self._block = block

    def compose(self) -> ComposeResult:
        yield self._block


class TestFormatHeader:
    def _fmt(self, name: str, args: dict) -> str:
        block = ToolCallBlock(name, args, "tid")
        return block._format_header(name, args)

    def test_bash(self) -> None:
        assert self._fmt("bash", {"command": "ls -la"}) == "$ ls -la"

    def test_read_write_edit(self) -> None:
        assert self._fmt("read", {"path": "/a"}) == "Read /a"
        assert self._fmt("write", {"path": "/b"}) == "Write /b"
        assert self._fmt("edit", {"path": "/c"}) == "Edit /c"

    def test_grep(self) -> None:
        assert self._fmt("grep", {"pattern": "foo", "path": "/src"}) == "Search foo in /src"

    def test_ls_tree_defaults(self) -> None:
        assert self._fmt("ls", {}) == "List ."
        assert self._fmt("tree", {}) == "Tree ."

    def test_todo_write(self) -> None:
        assert self._fmt("todo_write", {}) == "Update to-do list"

    def test_web(self) -> None:
        assert self._fmt("web_search", {"query": "q"}) == "Web search: q"
        assert self._fmt("web_crawl", {"url": "u"}) == "Web crawl: u"

    def test_unknown(self) -> None:
        assert self._fmt("mystery", {}) == "Tool: mystery"


class TestToolCallStreaming:
    async def test_streaming_lifecycle(self) -> None:
        block = ToolCallBlock("read", {"path": "/a"}, "t1")
        async with _BlockApp(block).run_test() as pilot:
            await pilot.pause()
            assert block.is_streaming is False
            block.start_streaming()
            assert block.is_streaming is True
            block.update_args({"path": "/updated"})
            assert block.tool_args == {"path": "/updated"}
            block.finalize_streaming()
            assert block.is_streaming is False


class TestAgentResponseBlock:
    async def test_update_content(self) -> None:
        block = AgentResponseBlock("")
        async with _BlockApp(block).run_test() as pilot:
            await pilot.pause()
            block.update_content("# Hello\n\nworld")
            assert "Hello" in block._text


class TestShellResultBlock:
    async def test_append_output(self) -> None:
        block = ShellResultBlock("line1")
        async with _BlockApp(block).run_test() as pilot:
            await pilot.pause()
            block.append_output("line2")
            assert "line1" in block._text
            assert "line2" in block._text


class TestDiffBlock:
    def test_make_diff_changes(self) -> None:
        block = DiffBlock("/f.py", "a\nb\n", "a\nc\n")
        diff = block._make_diff("a\nb\n", "a\nc\n")
        assert "-b" in diff
        assert "+c" in diff
        assert "f.py" in diff

    def test_make_diff_no_changes(self) -> None:
        block = DiffBlock("/f.py", "same\n", "same\n")
        assert block._make_diff("same\n", "same\n") == "(no changes)"
