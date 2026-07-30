"""HarnessProfile 测试：增量/排除语义、merge、注册表查找。"""

from __future__ import annotations

import pytest
from langchain.agents.middleware.types import AgentMiddleware

from mini_opencode.agents.profile import (
    HarnessProfile,
    HarnessProfileConfig,
    clear_harness_registry,
    merge_harness_profiles,
    normalize_model_spec,
    register_harness_profile,
    resolve_harness_profile,
    validate_profile_key,
)


class AlphaMiddleware(AgentMiddleware):
    pass


class BetaMiddleware(AgentMiddleware):
    pass


@pytest.fixture(autouse=True)
def _clean_registry():
    clear_harness_registry()
    yield
    clear_harness_registry()


class TestProfileKey:
    def test_valid_keys(self) -> None:
        validate_profile_key("openai")
        validate_profile_key("openai:gpt-5.4")

    @pytest.mark.parametrize("key", ["", "  ", "a:b:c", ":model", "provider:"])
    def test_invalid_keys(self, key: str) -> None:
        with pytest.raises(ValueError):
            validate_profile_key(key)


class TestHarnessProfile:
    def test_defaults_empty(self) -> None:
        p = HarnessProfile()
        assert p.base_system_prompt is None
        assert p.excluded_tools == frozenset()
        assert p.materialize_extra_middleware() == []

    def test_tool_description_overrides_frozen(self) -> None:
        p = HarnessProfile(tool_description_overrides={"ls": "custom"})
        with pytest.raises(TypeError):
            p.tool_description_overrides["ls"] = "mutated"  # type: ignore[index]

    def test_extra_middleware_sequence_frozen_to_tuple(self) -> None:
        mws = [AlphaMiddleware()]
        p = HarnessProfile(extra_middleware=mws)
        mws.append(BetaMiddleware())
        assert len(p.materialize_extra_middleware()) == 1

    def test_extra_middleware_factory(self) -> None:
        p = HarnessProfile(extra_middleware=lambda: [AlphaMiddleware()])
        first = p.materialize_extra_middleware()
        second = p.materialize_extra_middleware()
        assert len(first) == 1
        assert first[0] is not second[0]

    def test_excluded_middleware_names_mixed_forms(self) -> None:
        p = HarnessProfile(excluded_middleware=frozenset({AlphaMiddleware, "BetaMiddleware"}))
        assert p.excluded_middleware_names() == {"AlphaMiddleware", "BetaMiddleware"}

    def test_scaffolding_exclusion_rejected(self) -> None:
        with pytest.raises(ValueError, match="scaffolding"):
            HarnessProfile(excluded_middleware=frozenset({"ToolGuardMiddleware"}))

    @pytest.mark.parametrize("entry", ["", " ", "a:b", "_Private"])
    def test_malformed_string_entries_rejected(self, entry: str) -> None:
        with pytest.raises(ValueError):
            HarnessProfile(excluded_middleware=frozenset({entry}))

    def test_apply_prompt_suffix(self) -> None:
        p = HarnessProfile(system_prompt_suffix="Be brief.")
        assert p.apply_prompt("Base.") == "Base.\n\nBe brief."

    def test_apply_prompt_base_replacement(self) -> None:
        p = HarnessProfile(base_system_prompt="New base.", system_prompt_suffix="S.")
        assert p.apply_prompt("Old base.") == "New base.\n\nS."


class TestMerge:
    def test_scalar_override_wins(self) -> None:
        merged = merge_harness_profiles(
            HarnessProfile(system_prompt_suffix="base"),
            HarnessProfile(system_prompt_suffix="override"),
        )
        assert merged.system_prompt_suffix == "override"

    def test_scalar_inherits_when_unset(self) -> None:
        merged = merge_harness_profiles(
            HarnessProfile(system_prompt_suffix="base"),
            HarnessProfile(),
        )
        assert merged.system_prompt_suffix == "base"

    def test_excluded_sets_union(self) -> None:
        merged = merge_harness_profiles(
            HarnessProfile(excluded_tools=frozenset({"bash"})),
            HarnessProfile(excluded_tools=frozenset({"grep"})),
        )
        assert merged.excluded_tools == {"bash", "grep"}

    def test_tool_overrides_merge_override_wins(self) -> None:
        merged = merge_harness_profiles(
            HarnessProfile(tool_description_overrides={"ls": "base", "read": "b"}),
            HarnessProfile(tool_description_overrides={"ls": "over"}),
        )
        assert merged.tool_description_overrides["ls"] == "over"
        assert merged.tool_description_overrides["read"] == "b"

    def test_extra_middleware_merge_by_type(self) -> None:
        a1, a2, b = AlphaMiddleware(), AlphaMiddleware(), BetaMiddleware()
        merged = merge_harness_profiles(
            HarnessProfile(extra_middleware=[a1]),
            HarnessProfile(extra_middleware=[a2, b]),
        )
        result = merged.materialize_extra_middleware()
        assert result[0] is a2
        assert result[1] is b


class TestRegistry:
    def test_exact_match(self) -> None:
        register_harness_profile("openai:gpt-5.4", HarnessProfile(system_prompt_suffix="x"))
        assert resolve_harness_profile("openai:gpt-5.4").system_prompt_suffix == "x"

    def test_provider_fallback(self) -> None:
        register_harness_profile("openai", HarnessProfile(system_prompt_suffix="wide"))
        assert resolve_harness_profile("openai:any-model").system_prompt_suffix == "wide"

    def test_exact_merged_over_provider(self) -> None:
        register_harness_profile(
            "openai", HarnessProfile(excluded_tools=frozenset({"bash"}))
        )
        register_harness_profile(
            "openai:gpt-5.4", HarnessProfile(excluded_tools=frozenset({"grep"}))
        )
        resolved = resolve_harness_profile("openai:gpt-5.4")
        assert resolved.excluded_tools == {"bash", "grep"}

    def test_no_match_returns_default(self) -> None:
        resolved = resolve_harness_profile("unknown:model")
        assert resolved == HarnessProfile()

    def test_default_key_fallback(self) -> None:
        register_harness_profile("default", HarnessProfile(system_prompt_suffix="d"))
        assert resolve_harness_profile("unknown:model").system_prompt_suffix == "d"

    def test_re_register_merges_additively(self) -> None:
        register_harness_profile("openai", HarnessProfile(excluded_tools=frozenset({"a"})))
        register_harness_profile("openai", HarnessProfile(excluded_tools=frozenset({"b"})))
        assert resolve_harness_profile("openai").excluded_tools == {"a", "b"}

    def test_malformed_spec_returns_default(self) -> None:
        assert resolve_harness_profile("a:b:c") == HarnessProfile()
        assert resolve_harness_profile("openai:") == HarnessProfile()


class TestNormalizeModelSpec:
    def test_slash_to_colon(self) -> None:
        assert normalize_model_spec("deepseek/deepseek-chat") == "deepseek:deepseek-chat"

    def test_with_provider(self) -> None:
        assert normalize_model_spec("qwen-plus", provider="dashscope") == "dashscope:qwen-plus"

    def test_already_spec_unchanged(self) -> None:
        assert normalize_model_spec("openai:gpt-5.4") == "openai:gpt-5.4"


class TestHarnessProfileConfig:
    def test_round_trip(self) -> None:
        config = HarnessProfileConfig(
            system_prompt_suffix="s",
            excluded_tools=frozenset({"bash"}),
            excluded_middleware=frozenset({"SummarizationMiddleware"}),
        )
        assert HarnessProfileConfig.from_dict(config.to_dict()) == config

    def test_from_dict_unknown_key_raises(self) -> None:
        with pytest.raises(TypeError, match="Unknown keys"):
            HarnessProfileConfig.from_dict({"bogus": 1})

    def test_to_harness_profile(self) -> None:
        config = HarnessProfileConfig(excluded_middleware=frozenset({"SummarizationMiddleware"}))
        profile = config.to_harness_profile()
        assert profile.excluded_middleware_names() == {"SummarizationMiddleware"}

    def test_register_accepts_config(self) -> None:
        register_harness_profile(
            "openai", HarnessProfileConfig(system_prompt_suffix="cfg")
        )
        assert resolve_harness_profile("openai").system_prompt_suffix == "cfg"

    def test_scaffolding_rejected_in_config(self) -> None:
        with pytest.raises(ValueError, match="scaffolding"):
            HarnessProfileConfig(excluded_middleware=frozenset({"ToolGuardMiddleware"}))
