"""ProviderProfile — declarative model-construction configuration.

Aligned with deepagents ``provider_profiles.py``: a ProviderProfile controls
only how the chat model is *built* (``init_chat_model`` kwargs, pre-init side
effects, runtime-derived kwargs). Runtime/harness behavior belongs in
:class:`mini_opencode.agents.profile.HarnessProfile`.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any

import structlog

from mini_opencode.profiles.keys import validate_profile_key

logger = structlog.get_logger()


@dataclass(frozen=True)
class ProviderProfile:
    """Declarative configuration for constructing a chat model.

    Attributes:
        init_kwargs: Static kwargs forwarded to the model constructor.
        pre_init: Side-effect callable invoked with the raw model spec before
            construction (e.g. minimum-version checks). Raise to abort.
        init_kwargs_factory: Zero-arg factory producing dynamic kwargs at
            resolution time (e.g. from environment variables). Factory output
            wins over ``init_kwargs`` on key collision.
    """

    init_kwargs: Mapping[str, Any] = field(default_factory=dict)
    pre_init: Callable[[str], None] | None = None
    init_kwargs_factory: Callable[[], dict[str, Any]] | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.init_kwargs, MappingProxyType):
            object.__setattr__(
                self,
                "init_kwargs",
                MappingProxyType(dict(self.init_kwargs)),
            )


_PROVIDER_REGISTRY: dict[str, ProviderProfile] = {}


def merge_provider_profiles(
    base: ProviderProfile, override: ProviderProfile
) -> ProviderProfile:
    """Layer ``override`` on top of ``base``.

    ``init_kwargs`` merge per key (override wins); ``pre_init`` callables
    chain (base first); ``init_kwargs_factory`` callables chain with the
    override's output winning on shared keys.
    """
    if base.pre_init is not None and override.pre_init is not None:
        base_pre, over_pre = base.pre_init, override.pre_init

        def chained_pre_init(spec: str) -> None:
            base_pre(spec)
            over_pre(spec)

        pre_init: Callable[[str], None] | None = chained_pre_init
    else:
        pre_init = override.pre_init or base.pre_init

    if base.init_kwargs_factory is not None and override.init_kwargs_factory is not None:
        base_factory, over_factory = base.init_kwargs_factory, override.init_kwargs_factory

        def chained_factory() -> dict[str, Any]:
            result = {**base_factory()}
            result.update(over_factory())
            return result

        factory: Callable[[], dict[str, Any]] | None = chained_factory
    else:
        factory = override.init_kwargs_factory or base.init_kwargs_factory

    return ProviderProfile(
        init_kwargs={**base.init_kwargs, **override.init_kwargs},
        pre_init=pre_init,
        init_kwargs_factory=factory,
    )


def register_provider_profile(key: str, profile: ProviderProfile) -> None:
    """Register a provider profile under ``provider`` or ``provider:model``.

    Registrations are additive: re-registering under the same key merges the
    new profile on top of the existing one.
    """
    validate_profile_key(key)
    existing = _PROVIDER_REGISTRY.get(key)
    if existing is not None:
        logger.info("provider_profile_merged", key=key)
        profile = merge_provider_profiles(existing, profile)
    _PROVIDER_REGISTRY[key] = profile


def clear_provider_registry() -> None:
    """Reset the provider registry (test isolation helper)."""
    _PROVIDER_REGISTRY.clear()


def get_provider_profile(spec: str) -> ProviderProfile | None:
    """Look up the provider profile for a model spec.

    Resolution: exact ``provider:model`` match → provider prefix → ``None``.
    When both exist they are merged (exact overrides provider).
    """
    if not spec or spec.count(":") > 1:
        return None
    provider, sep, model = spec.partition(":")
    if sep and (not provider or not model):
        return None

    exact = _PROVIDER_REGISTRY.get(spec)
    base = _PROVIDER_REGISTRY.get(provider) if sep else None
    if exact is not None and base is not None:
        return merge_provider_profiles(base, exact)
    if exact is not None:
        return exact
    return base


def apply_provider_profile(
    spec: str,
    kwargs: Mapping[str, Any] | None = None,
    *,
    run_pre_init: bool = True,
) -> dict[str, Any]:
    """Compose model constructor kwargs from the registered profile for ``spec``.

    Runs the profile's ``pre_init`` hook (unless suppressed) and returns a
    fresh dict combining ``init_kwargs``, factory output, and caller-supplied
    ``kwargs`` — caller kwargs take highest precedence. When no profile is
    registered, returns a copy of ``kwargs`` unchanged, so this is safe to
    call unconditionally at every model-construction site.
    """
    base: dict[str, Any] = dict(kwargs) if kwargs else {}
    profile = get_provider_profile(spec)
    if profile is None:
        return base

    if run_pre_init and profile.pre_init is not None:
        profile.pre_init(spec)

    merged: dict[str, Any] = dict(profile.init_kwargs)
    if profile.init_kwargs_factory is not None:
        merged.update(profile.init_kwargs_factory())
    merged.update(base)
    return merged
