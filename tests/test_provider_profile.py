"""ProviderProfile 测试：kwargs 合并、pre_init、factory、注册表查找。"""

from __future__ import annotations

import pytest

from mini_opencode.models.provider_profile import (
    ProviderProfile,
    apply_provider_profile,
    clear_provider_registry,
    get_provider_profile,
    merge_provider_profiles,
    register_provider_profile,
)


@pytest.fixture(autouse=True)
def _clean_registry():
    clear_provider_registry()
    yield
    clear_provider_registry()


class TestProviderProfile:
    def test_init_kwargs_frozen(self) -> None:
        p = ProviderProfile(init_kwargs={"temperature": 0})
        with pytest.raises(TypeError):
            p.init_kwargs["temperature"] = 2.0  # type: ignore[index]

    def test_defensive_copy(self) -> None:
        shared = {"temperature": 0}
        p = ProviderProfile(init_kwargs=shared)
        shared["temperature"] = 2.0
        assert p.init_kwargs["temperature"] == 0


class TestApplyProviderProfile:
    def test_no_profile_returns_kwargs_copy(self) -> None:
        kwargs = {"a": 1}
        result = apply_provider_profile("unknown:model", kwargs)
        assert result == {"a": 1}
        assert result is not kwargs

    def test_init_kwargs_applied(self) -> None:
        register_provider_profile("openai", ProviderProfile(init_kwargs={"use_responses_api": True}))
        result = apply_provider_profile("openai:gpt-5.4")
        assert result == {"use_responses_api": True}

    def test_caller_kwargs_win(self) -> None:
        register_provider_profile("openai", ProviderProfile(init_kwargs={"temperature": 0}))
        result = apply_provider_profile("openai:gpt-5.4", {"temperature": 0.9})
        assert result["temperature"] == 0.9

    def test_factory_wins_over_static(self) -> None:
        register_provider_profile(
            "p",
            ProviderProfile(
                init_kwargs={"temperature": 0, "timeout": 30},
                init_kwargs_factory=lambda: {"temperature": 0.7},
            ),
        )
        result = apply_provider_profile("p:m")
        assert result == {"temperature": 0.7, "timeout": 30}

    def test_pre_init_invoked_with_spec(self) -> None:
        calls: list[str] = []
        register_provider_profile("p", ProviderProfile(pre_init=calls.append))
        apply_provider_profile("p:m")
        assert calls == ["p:m"]

    def test_pre_init_suppressed(self) -> None:
        calls: list[str] = []
        register_provider_profile("p", ProviderProfile(pre_init=calls.append))
        apply_provider_profile("p:m", run_pre_init=False)
        assert calls == []

    def test_pre_init_raise_aborts(self) -> None:
        def failing(spec: str) -> None:
            raise RuntimeError("version too old")

        register_provider_profile("p", ProviderProfile(pre_init=failing))
        with pytest.raises(RuntimeError, match="version too old"):
            apply_provider_profile("p:m")


class TestRegistryLookup:
    def test_exact_over_provider(self) -> None:
        register_provider_profile("p", ProviderProfile(init_kwargs={"a": 1, "shared": "base"}))
        register_provider_profile("p:m", ProviderProfile(init_kwargs={"shared": "exact"}))
        profile = get_provider_profile("p:m")
        assert profile is not None
        assert dict(profile.init_kwargs) == {"a": 1, "shared": "exact"}

    def test_malformed_spec_returns_none(self) -> None:
        assert get_provider_profile("a:b:c") is None
        assert get_provider_profile("p:") is None
        assert get_provider_profile("") is None

    def test_invalid_key_rejected(self) -> None:
        with pytest.raises(ValueError):
            register_provider_profile("a:b:c", ProviderProfile())


class TestMergeSemantics:
    def test_pre_init_chains_base_first(self) -> None:
        order: list[str] = []
        merged = merge_provider_profiles(
            ProviderProfile(pre_init=lambda s: order.append("base")),
            ProviderProfile(pre_init=lambda s: order.append("override")),
        )
        assert merged.pre_init is not None
        merged.pre_init("spec")
        assert order == ["base", "override"]

    def test_factories_chain_override_wins(self) -> None:
        merged = merge_provider_profiles(
            ProviderProfile(init_kwargs_factory=lambda: {"a": 1, "shared": "base"}),
            ProviderProfile(init_kwargs_factory=lambda: {"shared": "over"}),
        )
        assert merged.init_kwargs_factory is not None
        assert merged.init_kwargs_factory() == {"a": 1, "shared": "over"}

    def test_re_register_merges(self) -> None:
        register_provider_profile("p", ProviderProfile(init_kwargs={"a": 1}))
        register_provider_profile("p", ProviderProfile(init_kwargs={"b": 2}))
        profile = get_provider_profile("p")
        assert profile is not None
        assert dict(profile.init_kwargs) == {"a": 1, "b": 2}
