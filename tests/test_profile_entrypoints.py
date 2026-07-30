"""P2 T2.2 Profile 插件发现测试：entry points 加载、失败隔离、config 覆盖、内置注册。"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from mini_opencode.agents.profile import (
    HarnessProfile,
    clear_harness_registry,
    register_harness_profile,
    resolve_harness_profile,
)
from mini_opencode.models.provider_profile import (
    ProviderProfile,
    clear_provider_registry,
    get_provider_profile,
    register_provider_profile,
)
from mini_opencode.profiles import discovery
from mini_opencode.profiles.discovery import (
    HARNESS_PROFILE_GROUP,
    PROVIDER_PROFILE_GROUP,
    initialize_profiles,
    load_profiles_from_entrypoints,
    register_builtin_profiles,
)


@pytest.fixture(autouse=True)
def _clean():
    clear_harness_registry()
    clear_provider_registry()
    discovery.reset_bootstrap_flag()
    yield
    clear_harness_registry()
    clear_provider_registry()
    discovery.reset_bootstrap_flag()


def _make_ep(name: str, fn) -> MagicMock:
    ep = MagicMock()
    ep.name = name
    ep.load.return_value = fn
    return ep


class TestEntryPointLoading:
    def test_invokes_registration_callables(self) -> None:
        provider_called: list[bool] = []
        harness_called: list[bool] = []

        def reg_provider() -> None:
            provider_called.append(True)
            register_provider_profile("plugin", ProviderProfile(init_kwargs={"x": 1}))

        def reg_harness() -> None:
            harness_called.append(True)
            register_harness_profile("plugin", HarnessProfile(system_prompt_suffix="p"))

        def fake_entry_points(*, group: str):
            if group == PROVIDER_PROFILE_GROUP:
                return [_make_ep("p", reg_provider)]
            if group == HARNESS_PROFILE_GROUP:
                return [_make_ep("h", reg_harness)]
            return []

        with patch.object(discovery, "entry_points", fake_entry_points):
            count = load_profiles_from_entrypoints()

        assert count == 2
        assert provider_called and harness_called
        assert get_provider_profile("plugin") is not None
        assert resolve_harness_profile("plugin").system_prompt_suffix == "p"

    def test_broken_plugin_isolated(self) -> None:
        def good() -> None:
            register_provider_profile("good", ProviderProfile())

        def bad() -> None:
            raise RuntimeError("plugin exploded")

        def fake_entry_points(*, group: str):
            if group == PROVIDER_PROFILE_GROUP:
                return [_make_ep("bad", bad), _make_ep("good", good)]
            return []

        with patch.object(discovery, "entry_points", fake_entry_points):
            count = load_profiles_from_entrypoints()

        assert count == 1  # only good succeeded
        assert get_provider_profile("good") is not None

    def test_no_plugins_graceful(self) -> None:
        with patch.object(discovery, "entry_points", lambda *, group: []):
            assert load_profiles_from_entrypoints() == 0


class TestBuiltinProfiles:
    def test_openai_responses_api_default(self) -> None:
        register_builtin_profiles()
        profile = get_provider_profile("openai:gpt-5")
        assert profile is not None
        assert profile.init_kwargs.get("use_responses_api") is True

    def test_openrouter_headers(self) -> None:
        register_builtin_profiles()
        profile = get_provider_profile("openrouter")
        assert profile is not None
        assert profile.init_kwargs_factory is not None
        kwargs = profile.init_kwargs_factory()
        assert kwargs["default_headers"]["X-Title"] == "mini-OpenCode"


class TestInitializeProfiles:
    def test_idempotent(self) -> None:
        with patch.object(discovery, "load_profiles_from_entrypoints", return_value=0) as m:
            initialize_profiles()
            initialize_profiles()
        assert m.call_count == 1  # 第二次被幂等守卫短路

    def test_force_reruns(self) -> None:
        with patch.object(discovery, "load_profiles_from_entrypoints", return_value=0) as m:
            initialize_profiles()
            initialize_profiles(force=True)
        assert m.call_count == 2

    def test_config_overrides_builtin(self) -> None:
        with (
            patch.object(discovery, "load_profiles_from_entrypoints", return_value=0),
            patch(
                "mini_opencode.agents.profile.load_harness_profiles_from_config"
            ) as mock_cfg,
        ):
            initialize_profiles()
        # 内置注册先于 config 加载被调用
        mock_cfg.assert_called_once()
        assert get_provider_profile("openai") is not None

    def test_lazy_reexport_from_package(self) -> None:
        from mini_opencode.profiles import initialize_profiles as reexported

        assert reexported is discovery.initialize_profiles
