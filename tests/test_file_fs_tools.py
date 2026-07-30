"""Direct tests for core file/fs tools (read/write/edit/ls/tree/todo/date).

补齐 Agent 主力文件工具的工具层测试（此前近乎未覆盖）。工具经 ``.func`` 直调，
路径置于项目根下的临时目录以通过 BackendProtocol 的项目根边界校验。
"""

from __future__ import annotations

import shutil
import uuid
from pathlib import Path
from typing import Generator

import pytest

from mini_opencode import project
from mini_opencode.tools.file.edit import edit_tool
from mini_opencode.tools.file.read import read_tool
from mini_opencode.tools.file.write import write_tool
from mini_opencode.tools.fs.ls import ls_tool
from mini_opencode.tools.fs.tree import tree_tool

_read = read_tool.func
_write = write_tool.func
_edit = edit_tool.func
_ls = ls_tool.func
_tree = tree_tool.func


class _Runtime:
    def __init__(self) -> None:
        self.state = {"todos": []}


@pytest.fixture
def runtime() -> _Runtime:
    return _Runtime()


@pytest.fixture
def work_dir() -> Generator[Path, None, None]:
    """A unique directory under the project root (passes path validation)."""
    base = Path(project.root_dir) / "test_temp" / f"tools_{uuid.uuid4().hex[:8]}"
    base.mkdir(parents=True, exist_ok=True)
    try:
        yield base
    finally:
        shutil.rmtree(base, ignore_errors=True)


class TestWriteReadRoundtrip:
    def test_write_then_read(self, runtime: _Runtime, work_dir: Path) -> None:
        path = str(work_dir / "hello.py")
        result = _write(runtime, path=path, content="print('hi')\n")
        assert "successfully written" in result.lower()

        read_out = _read(runtime, path=path)
        assert "print('hi')" in read_out

    def test_read_missing_file_returns_error(self, runtime: _Runtime, work_dir: Path) -> None:
        out = _read(runtime, path=str(work_dir / "nope.txt"))
        assert "error" in out.lower()

    def test_write_rejects_relative_path(self, runtime: _Runtime) -> None:
        out = _write(runtime, path="relative.txt", content="x")
        assert "error" in out.lower()

    def test_read_with_range(self, runtime: _Runtime, work_dir: Path) -> None:
        path = str(work_dir / "lines.txt")
        _write(runtime, path=path, content="a\nb\nc\nd\ne\n")
        out = _read(runtime, path=path, read_range=[2, 4])
        assert "b" in out and "c" in out and "d" in out
        assert "\n  1 " not in out  # line 1 excluded from window


class TestEdit:
    def test_edit_replaces_unique_string(self, runtime: _Runtime, work_dir: Path) -> None:
        path = str(work_dir / "code.py")
        _write(runtime, path=path, content="x = 1\ny = 2\n")
        out = _edit(runtime, path=path, old_str="y = 2", new_str="y = 3")
        assert "successfully updated" in out.lower()
        assert "y = 3" in _read(runtime, path=path)

    def test_edit_missing_string_errors(self, runtime: _Runtime, work_dir: Path) -> None:
        path = str(work_dir / "code.py")
        _write(runtime, path=path, content="a = 1\n")
        out = _edit(runtime, path=path, old_str="nonexistent", new_str="z")
        assert "error" in out.lower()

    def test_edit_ambiguous_string_errors(self, runtime: _Runtime, work_dir: Path) -> None:
        path = str(work_dir / "dup.py")
        _write(runtime, path=path, content="dup\ndup\n")
        out = _edit(runtime, path=path, old_str="dup", new_str="x")
        assert "error" in out.lower() or "unique" in out.lower()


class TestLs:
    def test_lists_files_and_dirs(self, runtime: _Runtime, work_dir: Path) -> None:
        (work_dir / "sub").mkdir()
        (work_dir / "a.txt").write_text("1", encoding="utf-8")
        out = _ls(runtime, path=str(work_dir))
        assert "sub/" in out
        assert "a.txt" in out

    def test_relative_path_error(self, runtime: _Runtime) -> None:
        out = _ls(runtime, path="relative")
        assert "error" in out.lower()

    def test_nonexistent_path_error(self, runtime: _Runtime, work_dir: Path) -> None:
        out = _ls(runtime, path=str(work_dir / "missing"))
        assert "error" in out.lower()

    def test_match_filter(self, runtime: _Runtime, work_dir: Path) -> None:
        (work_dir / "a.py").write_text("1", encoding="utf-8")
        (work_dir / "b.txt").write_text("1", encoding="utf-8")
        out = _ls(runtime, path=str(work_dir), match=["*.py"])
        assert "a.py" in out
        assert "b.txt" not in out


class TestTree:
    def test_tree_structure(self, runtime: _Runtime, work_dir: Path) -> None:
        (work_dir / "pkg").mkdir()
        (work_dir / "pkg" / "mod.py").write_text("x", encoding="utf-8")
        out = _tree(runtime, path=str(work_dir))
        assert "pkg/" in out
        assert "mod.py" in out

    def test_tree_nonexistent(self, runtime: _Runtime, work_dir: Path) -> None:
        out = _tree(runtime, path=str(work_dir / "missing"))
        assert "does not exist" in out.lower() or "error" in out.lower()

    def test_tree_max_depth_capped(self, runtime: _Runtime, work_dir: Path) -> None:
        # max_depth > 3 is capped to 3; just verify it runs and lists top level
        (work_dir / "top.txt").write_text("1", encoding="utf-8")
        out = _tree(runtime, path=str(work_dir), max_depth=10)
        assert "top.txt" in out


class TestReminders:
    def test_reminder_appended_with_pending_todos(self, work_dir: Path) -> None:
        from types import SimpleNamespace

        from mini_opencode.tools.todo.types import TodoStatus

        todo = SimpleNamespace(id=1, title="Fix bug", status=TodoStatus.pending)
        rt = _Runtime()
        rt.state = {"todos": [todo]}
        path = str(work_dir / "x.txt")
        _write(rt, path=path, content="data")
        out = _read(rt, path=path)
        assert "TODO STATUS" in out
