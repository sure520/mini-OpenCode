"""Tests for memory_config getters — pure config accessors with defaults."""

from __future__ import annotations

from unittest.mock import patch

from mini_opencode.config import memory_config as mc


def _patch_cfg(mapping: dict):
    """Patch get_config_section to resolve nested key lists against ``mapping``."""

    def fake(key):
        node = mapping
        keys = [key] if isinstance(key, str) else key
        for k in keys:
            if not isinstance(node, dict) or k not in node:
                return None
            node = node[k]
        return node

    return patch.object(mc, "get_config_section", side_effect=fake)


class TestScalarGetters:
    def test_memory_enabled_default(self) -> None:
        with _patch_cfg({}):
            assert isinstance(mc.get_memory_enabled(), bool)

    def test_memory_enabled_from_config(self) -> None:
        with _patch_cfg({"memory": {"enabled": False}}):
            assert mc.get_memory_enabled() is False

    def test_user_id_default(self) -> None:
        with _patch_cfg({}):
            assert mc.get_memory_user_id() == "default_user"

    def test_user_id_from_config(self) -> None:
        with _patch_cfg({"memory": {"user_id": "alice"}}):
            assert mc.get_memory_user_id() == "alice"

    def test_search_limit_default(self) -> None:
        with _patch_cfg({}):
            assert mc.get_memory_search_limit() == 5

    def test_search_limit_from_config(self) -> None:
        with _patch_cfg({"memory": {"search_limit": 10}}):
            assert mc.get_memory_search_limit() == 10

    def test_invalid_type_falls_back(self) -> None:
        with _patch_cfg({"memory": {"search_limit": "ten"}}):
            assert mc.get_memory_search_limit() == 5


class TestMem0Config:
    def test_none_when_absent(self) -> None:
        with _patch_cfg({}):
            assert mc.get_mem0_config() is None

    def test_returns_dict(self) -> None:
        with _patch_cfg({"memory": {"config": {"llm": {"provider": "openai"}}}}):
            assert mc.get_mem0_config() == {"llm": {"provider": "openai"}}

    def test_effective_config_defaults_when_no_user(self) -> None:
        with _patch_cfg({}):
            eff = mc.get_effective_memory_config()
            assert isinstance(eff, dict)

    def test_effective_config_merges(self) -> None:
        with _patch_cfg({"memory": {"config": {"custom_key": "v"}}}):
            eff = mc.get_effective_memory_config()
            assert eff["custom_key"] == "v"


class TestValidate:
    def test_disabled_returns_no_errors(self) -> None:
        with _patch_cfg({"memory": {"enabled": False}}):
            assert mc.validate_memory_config() == []

    def test_missing_openai_key_flagged(self) -> None:
        with _patch_cfg({"memory": {"enabled": True}}), patch.dict("os.environ", {}, clear=True):
            errors = mc.validate_memory_config()
            assert any("OPENAI_API_KEY" in e for e in errors)


class TestTiered:
    def test_tiered_enabled_default_false(self) -> None:
        with _patch_cfg({}):
            assert mc.get_tiered_memory_enabled() is False

    def test_tiered_enabled_true(self) -> None:
        with _patch_cfg({"memory": {"tiered": {"enabled": True}}}):
            assert mc.get_tiered_memory_enabled() is True

    def test_context_window_default(self) -> None:
        with _patch_cfg({}):
            assert mc.get_context_window_total_tokens() == 128000

    def test_context_window_from_config(self) -> None:
        with _patch_cfg({"memory": {"tiered": {"context_window_total_tokens": 64000}}}):
            assert mc.get_context_window_total_tokens() == 64000

    def test_memory_context_max_tokens_default(self) -> None:
        with _patch_cfg({}):
            assert mc.get_memory_context_max_tokens() == 3000

    def test_tiered_config_defaults(self) -> None:
        with _patch_cfg({}):
            cfg = mc.get_tiered_memory_config()
            assert cfg is not None
