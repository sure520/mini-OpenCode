"""LocalBackend 读写与路径安全测试。"""

from __future__ import annotations

import pytest

from mini_opencode.backends import DirEntry, LocalBackend


@pytest.fixture
def backend(tmp_path) -> LocalBackend:
    return LocalBackend(str(tmp_path))


class TestFileOperations:
    async def test_write_and_read_roundtrip(self, backend: LocalBackend, tmp_path) -> None:
        path = str(tmp_path / "a.txt")
        await backend.write_file(path, b"hello world")
        assert await backend.read_file(path) == b"hello world"

    async def test_write_creates_parent_dirs(self, backend: LocalBackend, tmp_path) -> None:
        path = str(tmp_path / "deep" / "nested" / "b.txt")
        await backend.write_file(path, b"data")
        assert await backend.read_file(path) == b"data"

    async def test_read_missing_file_raises(self, backend: LocalBackend, tmp_path) -> None:
        with pytest.raises(FileNotFoundError):
            await backend.read_file(str(tmp_path / "missing.txt"))

    async def test_list_dir(self, backend: LocalBackend, tmp_path) -> None:
        (tmp_path / "sub").mkdir()
        (tmp_path / "f.txt").write_bytes(b"xy")
        entries = await backend.list_dir(str(tmp_path))
        by_name = {e.name: e for e in entries}
        assert by_name["sub"].is_dir is True
        assert by_name["f.txt"].is_dir is False
        assert by_name["f.txt"].size == 2

    async def test_list_dir_on_file_raises(self, backend: LocalBackend, tmp_path) -> None:
        f = tmp_path / "x.txt"
        f.write_text("1")
        with pytest.raises(ValueError, match="not a directory"):
            await backend.list_dir(str(f))

    async def test_upload_files_batch(self, backend: LocalBackend, tmp_path) -> None:
        files = {
            str(tmp_path / "one.txt"): b"1",
            str(tmp_path / "d" / "two.txt"): b"2",
        }
        await backend.upload_files(files)
        for path, content in files.items():
            assert await backend.read_file(path) == content

    async def test_exists_and_is_dir(self, backend: LocalBackend, tmp_path) -> None:
        (tmp_path / "dir").mkdir()
        (tmp_path / "file.txt").write_text("x")
        assert await backend.exists(str(tmp_path / "dir"))
        assert await backend.is_dir(str(tmp_path / "dir"))
        assert await backend.exists(str(tmp_path / "file.txt"))
        assert not await backend.is_dir(str(tmp_path / "file.txt"))
        assert not await backend.exists(str(tmp_path / "nope"))


class TestPathSafety:
    async def test_relative_path_rejected(self, backend: LocalBackend) -> None:
        with pytest.raises(ValueError, match="not an absolute path"):
            await backend.read_file("relative/path.txt")

    async def test_traversal_rejected(self, backend: LocalBackend, tmp_path) -> None:
        with pytest.raises(ValueError, match="traversal"):
            await backend.read_file(str(tmp_path) + "/../outside.txt")

    async def test_outside_root_rejected(self, backend: LocalBackend, tmp_path) -> None:
        outside = tmp_path.parent / "outside.txt"
        with pytest.raises(ValueError, match="outside the allowed"):
            await backend.write_file(str(outside), b"x")

    async def test_exists_returns_false_for_outside_path(
        self, backend: LocalBackend, tmp_path
    ) -> None:
        outside = tmp_path.parent
        assert not await backend.exists(str(outside / "anything"))

    def test_sync_kernel_matches_async(self, backend: LocalBackend, tmp_path) -> None:
        path = str(tmp_path / "sync.txt")
        backend.write_file_sync(path, b"sync data")
        assert backend.read_file_sync(path) == b"sync data"
        assert backend.exists_sync(path)
        assert not backend.is_dir_sync(path)
        entries = backend.list_dir_sync(str(tmp_path))
        assert any(isinstance(e, DirEntry) and e.name == "sync.txt" for e in entries)
