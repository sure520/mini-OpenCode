"""Regression tests for the code-review fixes (baseline ad9c2b8).

Each test class maps to one review finding:
- C1 openai use_responses_api vs custom OpenAI-compatible endpoints
- C2 default backend frozen at import vs project.set_root_dir()
- C3 HarnessProfile provider-level resolution on bare model names
- C4 AgentsMdProvider user-level (home) path + opt-in default
- W5 broken-symlink stat tolerance + out-of-root vs not-exist messages
- W7 config_writer TOML corruption guard
- W8 SandboxBackend.write_file parent-dir derivation
- W9 LangGraphServer pipe deadlock (no unconsumed PIPE)
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from mini_opencode import project
from mini_opencode.backends import (
    LocalBackend,
    get_default_backend,
    set_default_backend,
)


class _Runtime:
    def __init__(self) -> None:
        self.state = {"todos": []}


@pytest.fixture
def runtime() -> _Runtime:
    return _Runtime()


@pytest.fixture
def restore_project_root():
    original = project.root_dir
    set_default_backend(None)
    yield
    project.set_root_dir(original)
    set_default_backend(None)


# ====================================================================
# C1 — use_responses_api must not leak onto custom endpoints
# ====================================================================


class _FakeChatOpenAI:
    def __init__(self, **kwargs) -> None:
        self.kwargs = kwargs


@pytest.fixture
def openai_profile_registry():
    from mini_opencode.models import provider_profile as pp
    from mini_opencode.profiles.discovery import register_builtin_profiles

    snapshot = dict(pp._PROVIDER_REGISTRY)
    pp._PROVIDER_REGISTRY.clear()
    register_builtin_profiles()
    yield
    pp._PROVIDER_REGISTRY.clear()
    pp._PROVIDER_REGISTRY.update(snapshot)


def _init_with_settings(settings: dict) -> _FakeChatOpenAI:
    import mini_opencode.models.chat_model as cm

    with (
        patch.object(cm, "get_config_section", lambda p: settings if p == ["models", "chat_model"] else None),
        patch.object(cm, "ChatOpenAI", _FakeChatOpenAI),
    ):
        return cm.init_chat_model()


class TestC1ResponsesApiGuard:
    def test_custom_api_base_strips_profile_flag(self, openai_profile_registry) -> None:
        model = _init_with_settings({
            "type": "openai",
            "model": "qwen3.5-plus",
            "api_key": "sk-test",
            "api_base": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        })
        assert "use_responses_api" not in model.kwargs

    def test_official_endpoint_keeps_profile_flag(self, openai_profile_registry) -> None:
        model = _init_with_settings({
            "type": "openai",
            "model": "gpt-4o",
            "api_key": "sk-test",
        })
        assert model.kwargs.get("use_responses_api") is True

    def test_explicit_user_flag_wins_over_guard(self, openai_profile_registry) -> None:
        model = _init_with_settings({
            "type": "openai",
            "model": "proxy-model",
            "api_key": "sk-test",
            "api_base": "https://my-responses-capable-proxy/v1",
            "use_responses_api": True,
        })
        assert model.kwargs.get("use_responses_api") is True


# ====================================================================
# C2 — default backend must follow project.set_root_dir()
# ====================================================================


class TestC2BackendFollowsRoot:
    def test_backend_rebuilt_after_root_change(
        self, tmp_path: Path, restore_project_root
    ) -> None:
        root_a = tmp_path / "a"
        root_b = tmp_path / "b"
        root_a.mkdir()
        root_b.mkdir()

        project.set_root_dir(root_a)
        assert Path(get_default_backend().root_dir) == root_a.resolve()

        project.set_root_dir(root_b)
        assert Path(get_default_backend().root_dir) == root_b.resolve()

    def test_explicit_override_not_rebuilt(
        self, tmp_path: Path, restore_project_root
    ) -> None:
        fixed_root = tmp_path / "fixed"
        other_root = tmp_path / "other"
        fixed_root.mkdir()
        other_root.mkdir()

        custom = LocalBackend(fixed_root)
        set_default_backend(custom)
        project.set_root_dir(other_root)
        assert get_default_backend() is custom

    def test_text_editor_follows_root_change(
        self, tmp_path: Path, restore_project_root
    ) -> None:
        from mini_opencode.tools.file.text_editor import TextEditor

        root_a = tmp_path / "a"
        root_b = tmp_path / "b"
        root_a.mkdir()
        root_b.mkdir()

        editor = TextEditor()  # constructed before the root switch (import-time analog)
        project.set_root_dir(root_a)
        assert Path(editor._backend.root_dir) == root_a.resolve()
        project.set_root_dir(root_b)
        assert Path(editor._backend.root_dir) == root_b.resolve()

    def test_file_tools_usable_after_root_switch(
        self, tmp_path: Path, restore_project_root, runtime: _Runtime
    ) -> None:
        from mini_opencode.tools.file.write import write_tool

        new_root = tmp_path / "workspace"
        new_root.mkdir()
        project.set_root_dir(new_root)
        out = write_tool.func(runtime, path=str(new_root / "f.txt"), content="ok")
        assert "outside the allowed project directory" not in out
        assert (new_root / "f.txt").read_text(encoding="utf-8") == "ok"


# ====================================================================
# C3 — provider-level HarnessProfile resolution for bare model names
# ====================================================================


class TestC3HarnessProviderResolution:
    def test_bare_model_name_hits_provider_registration(self) -> None:
        from mini_opencode.agents import profile as profile_mod
        from mini_opencode.agents.profile import (
            HarnessProfile,
            normalize_model_spec,
            register_harness_profile,
            resolve_harness_profile,
        )

        snapshot = dict(profile_mod._HARNESS_REGISTRY)
        try:
            marker = HarnessProfile(system_prompt_suffix="deepseek-tuned")
            register_harness_profile("deepseek", marker)
            resolved = resolve_harness_profile(
                normalize_model_spec("deepseek-chat", provider="deepseek")
            )
            assert resolved.system_prompt_suffix == "deepseek-tuned"
            # Regression baseline: without provider the lookup misses
            missed = resolve_harness_profile(normalize_model_spec("deepseek-chat"))
            assert missed.system_prompt_suffix != "deepseek-tuned"
        finally:
            profile_mod._HARNESS_REGISTRY.clear()
            profile_mod._HARNESS_REGISTRY.update(snapshot)


# ====================================================================
# C4 — AgentsMdProvider user-level path + opt-in default
# ====================================================================


class TestC4AgentsMdProvider:
    async def test_user_level_path_outside_backend_root_is_readable(
        self, tmp_path: Path
    ) -> None:
        from mini_opencode.services.memory.agents_md_provider import AgentsMdProvider

        project_root = tmp_path / "proj"
        project_root.mkdir()
        fake_home = tmp_path / "home" / ".mini-opencode"
        fake_home.mkdir(parents=True)
        (fake_home / "AGENTS.md").write_text("user level memory", encoding="utf-8")

        provider = AgentsMdProvider(
            backend=LocalBackend(project_root),
            search_paths=[
                str(project_root / ".mini-opencode" / "AGENTS.md"),  # missing
                str(fake_home / "AGENTS.md"),  # outside backend root
            ],
        )
        assert await provider.load() == "user level memory"

    async def test_project_path_still_served_by_backend(self, tmp_path: Path) -> None:
        from mini_opencode.services.memory.agents_md_provider import AgentsMdProvider

        project_root = tmp_path / "proj"
        (project_root / ".mini-opencode").mkdir(parents=True)
        (project_root / ".mini-opencode" / "AGENTS.md").write_text(
            "project memory", encoding="utf-8"
        )
        provider = AgentsMdProvider(
            backend=LocalBackend(project_root),
            search_paths=[str(project_root / ".mini-opencode" / "AGENTS.md")],
        )
        assert await provider.load() == "project memory"

    def test_registration_is_opt_in(self, monkeypatch: pytest.MonkeyPatch) -> None:
        import mini_opencode.agents.session as session_mod

        class _StubProvider:
            def __init__(self, *a, **k) -> None:
                pass

            name = "stub"

            def get_tool_schemas(self):
                return []

        registered: list[str] = []

        class _RecordingManager:
            def add_provider(self, provider) -> None:  # noqa: ANN001
                registered.append(getattr(provider, "name", "?"))

        def _config(path, value):  # noqa: ANN001
            def get_config_section(p):  # noqa: ANN001
                return value if p == path else None

            return get_config_section

        monkeypatch.setattr(session_mod, "MemoryManager", _RecordingManager)
        monkeypatch.setattr(session_mod, "MemoryStore", _StubProvider)
        monkeypatch.setattr(
            session_mod,
            "Mem0Provider",
            type("M", (), {"__init__": lambda self, **k: None, "is_available": lambda self: False}),
        )
        monkeypatch.setattr(session_mod, "LocalMemoryProvider", _StubProvider)

        # Default (unset) → agents_md NOT registered
        monkeypatch.setattr(
            session_mod, "get_config_section",
            _config(["memory", "agents_md", "enabled"], None),
        )
        registered.clear()
        session_mod.build_memory_manager()
        assert not any("agents_md" in n for n in registered)

        # Explicit opt-in → registered
        monkeypatch.setattr(
            session_mod, "get_config_section",
            _config(["memory", "agents_md", "enabled"], True),
        )
        registered.clear()
        session_mod.build_memory_manager()
        assert any(n == "agents_md" for n in registered)


# ====================================================================
# W5 — stat tolerance + out-of-root vs not-exist wording
# ====================================================================


class TestW5LsTree:
    def test_ls_out_of_root_reports_boundary(
        self, tmp_path: Path, runtime: _Runtime
    ) -> None:
        from mini_opencode.tools.fs.ls import ls_tool

        out = ls_tool.func(runtime, path=str(tmp_path))
        assert "outside the allowed project directory" in out

    def test_tree_out_of_root_reports_boundary(
        self, tmp_path: Path, runtime: _Runtime
    ) -> None:
        from mini_opencode.tools.fs.tree import tree_tool

        out = tree_tool.func(runtime, path=str(tmp_path))
        assert "outside the allowed project directory" in out

    def test_tree_relative_path_resolved_from_project_root(
        self, tmp_path: Path, restore_project_root, runtime: _Runtime
    ) -> None:
        from mini_opencode.tools.fs.tree import tree_tool

        root = tmp_path / "proj"
        (root / "sub").mkdir(parents=True)
        (root / "sub" / "f.txt").write_text("x", encoding="utf-8")
        project.set_root_dir(root)

        out = tree_tool.func(runtime, path="sub", max_depth=1)
        assert "does not exist" not in out
        assert "f.txt" in out

    def test_list_dir_survives_broken_symlink(self, tmp_path: Path) -> None:
        target = tmp_path / "missing-target"
        link = tmp_path / "dangling"
        try:
            link.symlink_to(target)
        except OSError:
            pytest.skip("symlink creation not permitted on this system")
        backend = LocalBackend(tmp_path)
        entries = backend.list_dir_sync(str(tmp_path))
        assert any(e.name == "dangling" for e in entries)


# ====================================================================
# W7 — TOML config must not be overwritten with YAML
# ====================================================================


class TestW7TomlConfigGuard:
    @pytest.fixture
    def toml_config(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
        cfg = tmp_path / "config.toml"
        cfg.write_text('[models.chat_model]\nmodel = "deepseek-chat"\n', encoding="utf-8")
        monkeypatch.setenv("MINI_OPENCODE_CONFIG", str(cfg))
        return cfg

    def test_load_dispatches_on_toml_suffix(self, toml_config: Path) -> None:
        from mini_opencode.config.config_writer import load_raw_config

        data = load_raw_config()
        assert data["models"]["chat_model"]["model"] == "deepseek-chat"

    def test_save_refuses_toml_and_preserves_file(self, toml_config: Path) -> None:
        from mini_opencode.config.config_writer import save_raw_config

        before = toml_config.read_text(encoding="utf-8")
        with pytest.raises(ValueError, match="TOML"):
            save_raw_config({"models": {}})
        assert toml_config.read_text(encoding="utf-8") == before


# ====================================================================
# W8 — sandbox write_file parent-dir derivation
# ====================================================================


class _RecordingExecutor:
    def __init__(self) -> None:
        self.commands: list[str] = []

    async def execute(self, sandbox_id: str, command: str, timeout: int = 30):
        self.commands.append(command)
        return SimpleNamespace(stdout="", stderr="", error_message="", exit_code=0)


class TestW8SandboxWriteFile:
    async def test_bare_filename_skips_mkdir(self) -> None:
        from mini_opencode.backends.sandbox import SandboxBackend

        executor = _RecordingExecutor()
        backend = SandboxBackend(executor, "sb1")  # type: ignore[arg-type]
        await backend.write_file("out.txt", b"data")
        assert "mkdir" not in executor.commands[0]

    async def test_nested_path_creates_parent_only(self) -> None:
        from mini_opencode.backends.sandbox import SandboxBackend

        executor = _RecordingExecutor()
        backend = SandboxBackend(executor, "sb1")  # type: ignore[arg-type]
        await backend.write_file("a/b/out.txt", b"data")
        assert "mkdir -p a/b" in executor.commands[0]
        assert "mkdir -p a/b/out.txt" not in executor.commands[0]


# ====================================================================
# W9 — server subprocess must not use unconsumed PIPE
# ====================================================================


class _FakeProcess:
    def __init__(self) -> None:
        self.terminated = False

    def poll(self):
        return 0 if self.terminated else None

    def terminate(self) -> None:
        self.terminated = True

    def wait(self, timeout=None) -> int:  # noqa: ANN001
        return 0


class TestW9ServerOutput:
    def test_default_output_is_devnull(self) -> None:
        import mini_opencode.server.langgraph_server as srv

        captured: dict = {}

        def fake_popen(cmd, **kwargs):  # noqa: ANN001
            captured.update(kwargs)
            return _FakeProcess()

        server = srv.LangGraphServer(port=29876)
        with patch.object(srv.subprocess, "Popen", fake_popen):
            server.start(wait=False)
        assert captured["stdout"] == subprocess.DEVNULL
        assert captured["stderr"] == subprocess.DEVNULL
        server.stop()

    def test_log_path_redirects_and_closes(self, tmp_path: Path) -> None:
        import mini_opencode.server.langgraph_server as srv

        captured: dict = {}

        def fake_popen(cmd, **kwargs):  # noqa: ANN001
            captured.update(kwargs)
            return _FakeProcess()

        log_path = tmp_path / "logs" / "server.log"
        server = srv.LangGraphServer(port=29877, log_path=log_path)
        with patch.object(srv.subprocess, "Popen", fake_popen):
            server.start(wait=False)
        assert captured["stdout"] is not subprocess.PIPE
        assert captured["stderr"] == subprocess.STDOUT
        assert log_path.parent.exists()
        server.stop()
        assert server._log_file is None
