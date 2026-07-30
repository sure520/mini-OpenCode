"""Profile discovery — entry points + config-file registration.

对齐 deepagents 的插件机制：唯一"插件"入口是基于 ``importlib.metadata``
entry points 的 Profile 注册，仅两个 group（``mini_opencode.provider_profiles``
/ ``mini_opencode.harness_profiles``），使用 ``mini_opencode.*`` 命名空间避免
误加载为 deepagents 编写的第三方插件。

每个 entry point 解析为一个零参注册 callable，由它调用 P1 的
``register_provider_profile`` / ``register_harness_profile`` 写入全局注册表。
"""

from __future__ import annotations

from importlib.metadata import entry_points

import structlog

logger = structlog.get_logger()

PROVIDER_PROFILE_GROUP = "mini_opencode.provider_profiles"
HARNESS_PROFILE_GROUP = "mini_opencode.harness_profiles"
PROFILE_ENTRY_GROUPS = (PROVIDER_PROFILE_GROUP, HARNESS_PROFILE_GROUP)

_bootstrapped = False


def load_profiles_from_entrypoints() -> int:
    """Discover and invoke every registered Profile registration callable.

    Each entry point resolves to a zero-arg callable. Failures are logged and
    skipped so one broken plugin never blocks the rest.

    Returns:
        The number of successfully invoked registration callables.
    """
    count = 0
    for group in PROFILE_ENTRY_GROUPS:
        try:
            eps = entry_points(group=group)
        except Exception as e:  # noqa: BLE001 — importlib API variance
            logger.warning("profile_entrypoints_query_failed", group=group, error=str(e))
            continue
        for ep in eps:
            try:
                register_fn = ep.load()
                register_fn()
                count += 1
            except Exception as e:  # noqa: BLE001 — one bad plugin must not abort
                logger.warning(
                    "profile_entrypoint_load_failed", name=ep.name, error=str(e)
                )
    return count


def register_builtin_profiles() -> None:
    """Register the built-in provider/harness profiles shipped with mini-OpenCode.

    These mirror deepagents' baked-in defaults: enable OpenAI's Responses API
    and inject OpenRouter app-attribution headers. Kept minimal and additive —
    users layer overrides via config or their own entry points.
    """
    import os

    from mini_opencode.models.provider_profile import (
        ProviderProfile,
        register_provider_profile,
    )

    register_provider_profile(
        "openai", ProviderProfile(init_kwargs={"use_responses_api": True})
    )
    register_provider_profile(
        "openrouter",
        ProviderProfile(
            init_kwargs_factory=lambda: {
                "default_headers": {"X-Title": "mini-OpenCode"},
                **(
                    {"base_url": os.environ["OPENROUTER_BASE_URL"]}
                    if os.environ.get("OPENROUTER_BASE_URL")
                    else {}
                ),
            }
        ),
    )


def initialize_profiles(*, force: bool = False) -> None:
    """Bootstrap all profiles: built-ins → entry points → config file.

    Idempotent by default (runs once per process). Config-file registrations
    layer last so they override same-key entry-point/built-in registrations
    (additive merge).

    Args:
        force: Re-run even if already bootstrapped (test isolation).
    """
    global _bootstrapped
    if _bootstrapped and not force:
        return

    register_builtin_profiles()
    load_profiles_from_entrypoints()

    from mini_opencode.agents.profile import load_harness_profiles_from_config

    load_harness_profiles_from_config()
    _bootstrapped = True


def reset_bootstrap_flag() -> None:
    """Reset the one-shot bootstrap guard (test isolation helper)."""
    global _bootstrapped
    _bootstrapped = False
