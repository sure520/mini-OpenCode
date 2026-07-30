"""Tests for config_writer — safe config.yaml read/write and profile/mode management.

Tests point ``MINI_OPENCODE_CONFIG`` at a temp file so real config.yaml is never
touched, and reset the config cache around each test.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Generator

import pytest

from mini_opencode.config import config_writer as cw
from mini_opencode.config.config import reset_config_cache


@pytest.fixture
def temp_config(tmp_path: Path) -> Generator[Path, None, None]:
    cfg_path = tmp_path / "config.yaml"
    prev = os.environ.get("MINI_OPENCODE_CONFIG")
    os.environ["MINI_OPENCODE_CONFIG"] = str(cfg_path)
    reset_config_cache()
    try:
        yield cfg_path
    finally:
        if prev is None:
            os.environ.pop("MINI_OPENCODE_CONFIG", None)
        else:
            os.environ["MINI_OPENCODE_CONFIG"] = prev
        reset_config_cache()


def _profile(name: str = "p1", model: str = "deepseek-chat") -> dict:
    return {"name": name, "type": "deepseek", "model": model, "api_key": "$KEY"}


class TestRawRoundtrip:
    def test_load_missing_returns_empty(self, temp_config: Path) -> None:
        assert cw.load_raw_config() == {}

    def test_save_and_load(self, temp_config: Path) -> None:
        cw.save_raw_config({"agent": {"profile": "coding"}})
        assert cw.load_raw_config() == {"agent": {"profile": "coding"}}

    def test_env_tokens_not_expanded(self, temp_config: Path) -> None:
        cw.save_raw_config({"models": {"chat_model": {"api_key": "$SECRET"}}})
        raw = cw.load_raw_config()
        assert raw["models"]["chat_model"]["api_key"] == "$SECRET"

    def test_non_mapping_root_rejected(self, temp_config: Path) -> None:
        temp_config.write_text("- a\n- b\n", encoding="utf-8")
        with pytest.raises(ValueError, match="must be a mapping"):
            cw.load_raw_config()


class TestModelProfiles:
    def test_add_and_list(self, temp_config: Path) -> None:
        cw.add_model_profile(_profile("p1"))
        names = [p["name"] for p in cw.list_model_profiles()]
        assert "p1" in names

    def test_add_is_idempotent_upsert(self, temp_config: Path) -> None:
        cw.add_model_profile(_profile("p1", "m1"))
        cw.add_model_profile(_profile("p1", "m2"))
        profiles = [p for p in cw.list_model_profiles() if p["name"] == "p1"]
        assert len(profiles) == 1
        assert profiles[0]["model"] == "m2"

    def test_remove(self, temp_config: Path) -> None:
        cw.add_model_profile(_profile("p1"))
        cw.remove_model_profile("p1")
        assert all(p["name"] != "p1" for p in cw.list_model_profiles())

    def test_remove_absent_is_noop(self, temp_config: Path) -> None:
        cw.remove_model_profile("nope")  # must not raise

    def test_add_missing_fields_rejected(self, temp_config: Path) -> None:
        with pytest.raises(ValueError, match="missing required fields"):
            cw.add_model_profile({"name": "x"})

    def test_add_invalid_type_rejected(self, temp_config: Path) -> None:
        bad = {"name": "x", "type": "bogus", "model": "m", "api_key": "k"}
        with pytest.raises(ValueError, match="Invalid model type"):
            cw.add_model_profile(bad)


class TestActivateModel:
    def test_set_active_copies_fields(self, temp_config: Path) -> None:
        cw.add_model_profile(_profile("p1", "deepseek-chat"))
        activated = cw.set_active_chat_model("p1")
        assert activated["model"] == "deepseek-chat"
        raw = cw.load_raw_config()
        assert raw["models"]["chat_model"]["model"] == "deepseek-chat"
        assert raw["models"]["chat_model"]["api_key"] == "$KEY"

    def test_set_active_unknown_raises(self, temp_config: Path) -> None:
        with pytest.raises(KeyError, match="not found"):
            cw.set_active_chat_model("ghost")


class TestAgentMode:
    def test_set_and_get(self, temp_config: Path) -> None:
        cw.set_agent_mode("subagents")
        assert cw.get_agent_mode() == "subagents"
        raw = cw.load_raw_config()
        assert raw["workflow"]["enabled"] is True

    def test_get_defaults_single(self, temp_config: Path) -> None:
        assert cw.get_agent_mode() == "single"

    def test_invalid_mode_rejected(self, temp_config: Path) -> None:
        with pytest.raises(ValueError, match="Invalid agent mode"):
            cw.set_agent_mode("bogus")

    def test_get_normalizes_invalid_stored(self, temp_config: Path) -> None:
        cw.save_raw_config({"workflow": {"default_mode": "garbage"}})
        assert cw.get_agent_mode() == "single"


class TestSeedFromChatModel:
    def test_profiles_seeded_from_chat_model(self, temp_config: Path) -> None:
        cw.save_raw_config(
            {"models": {"chat_model": {"type": "deepseek", "model": "seed-model", "api_key": "$K"}}}
        )
        names = [p["name"] for p in cw.list_model_profiles()]
        assert any("seed-model" in n for n in names)
