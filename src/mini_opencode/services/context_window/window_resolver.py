"""Per-model context window resolution.

Single source of truth for a model's effective context window (input token
limit). Resolution order:

1. Explicit ``context_window`` in ``config.yaml`` for that model.
2. ``litellm.get_model_info(model).max_input_tokens`` (auto-detection).
3. A built-in default table for models litellm does not know.
4. A global fallback (128k) — applied by :meth:`resolve` only, never by
   :meth:`resolve_optional` (which returns ``None`` for unknown models).
"""

from __future__ import annotations

import structlog

from mini_opencode.config import get_config_section

logger = structlog.get_logger()

_FALLBACK_CONTEXT_WINDOW = 128_000

# Windows for models litellm cannot resolve. Keyed by both the profile name
# and the litellm model string so either form matches.
_DEFAULT_CONTEXT_WINDOWS: dict[str, int] = {
    "deepseek-chat": 65536,
    "deepseek/deepseek-chat": 65536,
    "deepseek-reasoner": 65536,
    "openai/kimi-k2.5": 131072,
    "openai/kimi-vl": 131072,
    "openai/qwen-vl-max": 32768,
    "openai/qwen3.5-plus": 131072,
}

# config.yaml sections scanned for explicit ``context_window`` overrides.
_LIST_SOURCES: tuple[list[str], ...] = (
    ["models", "model_pool", "text_models"],
    ["models", "model_pool", "multimodal_models"],
    ["models", "profiles"],
)
_DICT_SOURCES: tuple[list[str], ...] = (
    ["models", "chat_model"],
    ["models", "vlm_model"],
)


def _model_aliases(model_name: str) -> list[str]:
    """Return lookup aliases for a model name (with and without provider prefix)."""
    aliases = [model_name]
    if "/" in model_name:
        aliases.append(model_name.split("/", 1)[1])
    return aliases


class ContextWindowResolver:
    """Resolve the effective context window for a given model name."""

    def __init__(self, fallback: int = _FALLBACK_CONTEXT_WINDOW) -> None:
        self._fallback = fallback
        self._litellm_cache: dict[str, int | None] = {}

    def _config_windows(self) -> dict[str, int]:
        windows: dict[str, int] = {}

        def _register(entry: object) -> None:
            if not isinstance(entry, dict):
                return
            raw = entry.get("context_window")
            if not isinstance(raw, int) or raw <= 0:
                return
            for key in ("name", "model"):
                value = entry.get(key)
                if isinstance(value, str) and value:
                    windows[value] = raw

        for path in _LIST_SOURCES:
            section = get_config_section(list(path))
            if isinstance(section, list):
                for entry in section:
                    _register(entry)
        for path in _DICT_SOURCES:
            _register(get_config_section(list(path)))
        return windows

    def _litellm_window(self, model_name: str) -> int | None:
        if model_name in self._litellm_cache:
            return self._litellm_cache[model_name]
        result: int | None = None
        try:
            import litellm

            info = litellm.get_model_info(model_name)
            value = info.get("max_input_tokens") if isinstance(info, dict) else None
            if isinstance(value, int) and value > 0:
                result = value
        except Exception:
            result = None
        self._litellm_cache[model_name] = result
        return result

    def resolve_optional(self, model_name: str) -> int | None:
        """Resolve the window, or ``None`` when no source knows the model.

        Args:
            model_name: Profile name or litellm model string.

        Returns:
            The context window in tokens, or ``None`` if unknown.
        """
        if not model_name:
            return None
        aliases = _model_aliases(model_name)

        config_windows = self._config_windows()
        for alias in aliases:
            if alias in config_windows:
                return config_windows[alias]

        for alias in aliases:
            window = self._litellm_window(alias)
            if window is not None:
                return window

        for alias in aliases:
            if alias in _DEFAULT_CONTEXT_WINDOWS:
                return _DEFAULT_CONTEXT_WINDOWS[alias]

        return None

    def resolve(self, model_name: str) -> int:
        """Resolve a concrete window, falling back to the global default."""
        return self.resolve_optional(model_name) or self._fallback

    def reset(self) -> None:
        """Clear memoized litellm lookups (e.g. after a config change)."""
        self._litellm_cache.clear()


_instance: ContextWindowResolver | None = None


def get_context_window_resolver() -> ContextWindowResolver:
    """Get or create the global resolver singleton."""
    global _instance
    if _instance is None:
        _instance = ContextWindowResolver()
    return _instance


def resolve_context_window(model_name: str) -> int:
    """Resolve a concrete context window (with global fallback)."""
    return get_context_window_resolver().resolve(model_name)


def resolve_context_window_optional(model_name: str) -> int | None:
    """Resolve a context window, or ``None`` if the model is unknown."""
    return get_context_window_resolver().resolve_optional(model_name)
