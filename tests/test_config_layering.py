"""配置系统增强测试：TOML 加载、分层合并、pydantic 验证。"""

from __future__ import annotations

from pathlib import Path

import pytest

from mini_opencode.config.loader import (
    ConfigMerger,
    build_layered_config,
    deep_merge,
    find_config_file,
    load_config_file,
    load_env_overrides,
)
from mini_opencode.config.schema import AppConfig, validate_config


class TestLoadConfigFile:
    def test_load_toml(self, tmp_path: Path) -> None:
        f = tmp_path / "config.toml"
        f.write_text('[agent]\nprofile = "coding"\ntimeout = 30\n', encoding="utf-8")
        data = load_config_file(f)
        assert data == {"agent": {"profile": "coding", "timeout": 30}}

    def test_load_yaml(self, tmp_path: Path) -> None:
        f = tmp_path / "config.yaml"
        f.write_text("agent:\n  profile: coding\n", encoding="utf-8")
        assert load_config_file(f) == {"agent": {"profile": "coding"}}

    def test_load_yml(self, tmp_path: Path) -> None:
        f = tmp_path / "config.yml"
        f.write_text("a: 1\n", encoding="utf-8")
        assert load_config_file(f) == {"a": 1}

    def test_unsupported_format_raises(self, tmp_path: Path) -> None:
        f = tmp_path / "config.json"
        f.write_text("{}", encoding="utf-8")
        with pytest.raises(ValueError, match="Unsupported config format"):
            load_config_file(f)

    def test_toml_nested_tables(self, tmp_path: Path) -> None:
        f = tmp_path / "config.toml"
        f.write_text(
            '[profiles.harness."deepseek"]\nsystem_prompt_suffix = "s"\n',
            encoding="utf-8",
        )
        data = load_config_file(f)
        assert data["profiles"]["harness"]["deepseek"]["system_prompt_suffix"] == "s"

    def test_empty_yaml_returns_empty_dict(self, tmp_path: Path) -> None:
        f = tmp_path / "config.yaml"
        f.write_text("", encoding="utf-8")
        assert load_config_file(f) == {}


class TestDeepMerge:
    def test_scalar_override(self) -> None:
        assert deep_merge({"a": 1}, {"a": 2}) == {"a": 2}

    def test_nested_merge(self) -> None:
        base = {"agent": {"profile": "coding", "mode": "ask"}}
        override = {"agent": {"mode": "deny"}}
        assert deep_merge(base, override) == {
            "agent": {"profile": "coding", "mode": "deny"}
        }

    def test_list_replaced_not_merged(self) -> None:
        assert deep_merge({"a": [1, 2]}, {"a": [3]}) == {"a": [3]}

    def test_dict_replaces_scalar(self) -> None:
        assert deep_merge({"a": 1}, {"a": {"b": 2}}) == {"a": {"b": 2}}

    def test_inputs_not_mutated(self) -> None:
        base = {"a": {"b": 1}}
        deep_merge(base, {"a": {"c": 2}})
        assert base == {"a": {"b": 1}}


class TestConfigMerger:
    def test_priority_order(self) -> None:
        merger = ConfigMerger()
        merger.add_layer({"x": "high"}, priority=30)
        merger.add_layer({"x": "low", "y": 1}, priority=10)
        assert merger.merge() == {"x": "high", "y": 1}

    def test_empty_merger(self) -> None:
        assert ConfigMerger().merge() == {}


class TestEnvOverrides:
    def test_nested_key_mapping(self) -> None:
        env = {"MINI_OPENCODE_AGENT__PERMISSION_MODE": "deny_dangerous"}
        assert load_env_overrides(env) == {
            "agent": {"permission_mode": "deny_dangerous"}
        }

    def test_scalar_parsing(self) -> None:
        env = {
            "MINI_OPENCODE_AGENT__REFLECTION_ENABLED": "false",
            "MINI_OPENCODE_TOOLS__TIMEOUT": "30",
        }
        result = load_env_overrides(env)
        assert result["agent"]["reflection_enabled"] is False
        assert result["tools"]["timeout"] == 30

    def test_config_path_env_reserved(self) -> None:
        env = {"MINI_OPENCODE_CONFIG": "somewhere/config.yaml"}
        assert load_env_overrides(env) == {}

    def test_unrelated_env_ignored(self) -> None:
        assert load_env_overrides({"PATH": "/usr/bin"}) == {}


class TestLayeredConfig:
    def test_user_project_env_priority(self, tmp_path: Path) -> None:
        user_dir = tmp_path / "user"
        user_dir.mkdir()
        (user_dir / "config.yaml").write_text(
            "agent:\n  profile: user-level\n  extra: from-user\n", encoding="utf-8"
        )
        merged = build_layered_config(
            {"agent": {"profile": "project-level"}},
            user_dir=user_dir,
            environ={"MINI_OPENCODE_AGENT__PERMISSION_MODE": "deny_dangerous"},
        )
        assert merged["agent"]["profile"] == "project-level"
        assert merged["agent"]["extra"] == "from-user"
        assert merged["agent"]["permission_mode"] == "deny_dangerous"

    def test_runtime_overrides_highest(self, tmp_path: Path) -> None:
        merged = build_layered_config(
            {"agent": {"profile": "project"}},
            user_dir=tmp_path / "nonexistent",
            environ={"MINI_OPENCODE_AGENT__PROFILE": "env"},
            runtime_overrides={"agent": {"profile": "runtime"}},
        )
        assert merged["agent"]["profile"] == "runtime"

    def test_user_toml_layer(self, tmp_path: Path) -> None:
        user_dir = tmp_path / "user"
        user_dir.mkdir()
        (user_dir / "config.toml").write_text(
            '[agent]\nprofile = "toml-user"\n', encoding="utf-8"
        )
        merged = build_layered_config({}, user_dir=user_dir, environ={})
        assert merged["agent"]["profile"] == "toml-user"

    def test_find_config_file_prefers_yaml(self, tmp_path: Path) -> None:
        (tmp_path / "config.yaml").write_text("a: 1", encoding="utf-8")
        (tmp_path / "config.toml").write_text("b = 2", encoding="utf-8")
        found = find_config_file(tmp_path)
        assert found is not None and found.suffix == ".yaml"


class TestConfigValidation:
    def test_valid_config(self) -> None:
        app = validate_config({
            "agent": {"profile": "coding", "permission_mode": "ask_sensitive"},
            "tools": {"enabled": ["read"]},
        })
        assert app.agent.profile == "coding"
        assert app.tools.enabled == ["read"]

    def test_defaults_applied(self) -> None:
        app = validate_config({})
        assert app.agent.permission_mode == "ask_sensitive"
        assert app.tools.mcp_enabled is True
        assert app.sandbox.provider == "docker"

    def test_invalid_permission_mode_rejected(self) -> None:
        with pytest.raises(ValueError, match="permission_mode"):
            validate_config({"agent": {"permission_mode": "yolo"}})

    def test_invalid_sandbox_provider_rejected(self) -> None:
        with pytest.raises(ValueError, match="provider"):
            validate_config({"sandbox": {"provider": "bogus"}})

    def test_extra_sections_allowed(self) -> None:
        app = validate_config({"models": {"chat_model": {"model": "x"}}})
        assert isinstance(app, AppConfig)
