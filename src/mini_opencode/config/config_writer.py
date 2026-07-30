"""Write config.yaml safely from the UI.

Key properties:
- Always load the *raw* YAML (never expands ``$ENV_VAR`` tokens), so API keys
  stored as ``$DEEPSEEK_API_KEY`` stay as-is on disk.
- Invalidates the in-memory cache after every write, so subsequent
  ``get_config_section`` calls see the updated values.
- Provides high-level helpers for the two UI actions shipped in this phase:
  adding/removing model profiles and switching the active chat model /
  agent mode.
"""

from __future__ import annotations

import os
from copy import deepcopy
from pathlib import Path
from typing import Any

import yaml

from mini_opencode.config.config import reset_config_cache, resolve_config_path

# Fields we copy onto ``models.chat_model`` when activating a profile.
# Keep this in sync with ``init_chat_model`` in ``models/chat_model.py``.
_CHAT_MODEL_FIELDS = (
    "type",
    "model",
    "api_base",
    "api_key",
    "temperature",
    "top_p",
    "max_tokens",
    "context_window",
    "timeout",
    "max_retries",
)


def get_config_path() -> Path:
    """Return the absolute path of the active config.yaml."""
    return resolve_config_path(
        os.getenv("MINI_OPENCODE_CONFIG", "config.yaml")
    )


def load_raw_config() -> dict[str, Any]:
    """Load the active config *without* env-var expansion.

    Dispatches on file suffix (YAML or TOML). Returns an empty dict if the
    file does not exist, so the writer can bootstrap a fresh config on
    first save.
    """
    path = get_config_path()
    if not path.exists():
        return {}
    if path.suffix.lower() == ".toml":
        import tomllib

        with path.open("rb") as f:
            data = tomllib.load(f)
    else:
        with path.open("r", encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
    if not isinstance(data, dict):
        raise ValueError(f"config root must be a mapping, got {type(data).__name__}")
    return data


def save_raw_config(config: dict[str, Any]) -> None:
    """Persist ``config`` to disk and invalidate the cache.

    Only YAML configs are writable — the stdlib has no TOML writer, and
    dumping YAML into a ``.toml`` file would corrupt it for the next
    ``tomllib.load``. TOML users must edit the file manually.

    YAML comments in the original file are lost because we only depend on
    the stdlib ``yaml`` module. This is an accepted trade-off: users already
    keep ``config.example.yaml`` as a comment-rich reference.

    Raises:
        ValueError: If the active config file is TOML.
    """
    path = get_config_path()
    if path.suffix.lower() == ".toml":
        raise ValueError(
            f"Cannot write to TOML config {path}: in-app config editing only "
            "supports YAML. Edit the file manually or switch to config.yaml."
        )
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        yaml.safe_dump(
            config,
            f,
            allow_unicode=True,
            sort_keys=False,
            default_flow_style=False,
        )
    reset_config_cache()


# ---------------------------------------------------------------------------
# Model profile management
# ---------------------------------------------------------------------------


def list_model_profiles() -> list[dict[str, Any]]:
    """Return all profiles registered under ``models.profiles``.

    The currently-active ``models.chat_model`` is exposed as a synthetic
    profile named ``"<current>"`` only if it does not already appear in
    the profiles list (matched by ``model`` + ``api_base``).
    """
    cfg = load_raw_config()
    profiles = _ensure_profiles_list(cfg)
    return deepcopy(profiles)


def add_model_profile(profile: dict[str, Any]) -> None:
    """Append a new model profile. Replaces any profile with the same ``name``."""
    _validate_profile(profile)
    cfg = load_raw_config()
    profiles = _ensure_profiles_list(cfg)
    name = profile["name"]
    # Remove any existing profile with the same name for idempotent upsert.
    profiles[:] = [p for p in profiles if p.get("name") != name]
    profiles.append(_normalize_profile(profile))
    cfg.setdefault("models", {})["profiles"] = profiles
    save_raw_config(cfg)


def remove_model_profile(name: str) -> None:
    """Delete the profile whose ``name`` matches ``name``. No-op if absent."""
    cfg = load_raw_config()
    profiles = _ensure_profiles_list(cfg)
    new_profiles = [p for p in profiles if p.get("name") != name]
    if len(new_profiles) == len(profiles):
        return
    cfg.setdefault("models", {})["profiles"] = new_profiles
    save_raw_config(cfg)


def set_active_chat_model(name: str) -> dict[str, Any]:
    """Copy the profile named ``name`` onto ``models.chat_model``.

    Returns the activated profile dict (normalized) for the caller to
    rebuild the agent with.
    """
    cfg = load_raw_config()
    profiles = _ensure_profiles_list(cfg)
    profile = next((p for p in profiles if p.get("name") == name), None)
    if profile is None:
        raise KeyError(f"Model profile not found: {name!r}")

    active: dict[str, Any] = {}
    for key in _CHAT_MODEL_FIELDS:
        if key in profile:
            active[key] = profile[key]
    cfg.setdefault("models", {})["chat_model"] = active
    save_raw_config(cfg)
    return deepcopy(profile)


# ---------------------------------------------------------------------------
# Agent mode management
# ---------------------------------------------------------------------------


VALID_AGENT_MODES = ("single", "workflow", "subagents")


def set_agent_mode(mode: str) -> None:
    """Persist the selected agent mode into ``workflow.default_mode``.

    Also flips ``workflow.enabled`` to ``true`` so the mode actually takes
    effect at next ``init_agent`` / hot-switch.
    """
    if mode not in VALID_AGENT_MODES:
        raise ValueError(
            f"Invalid agent mode: {mode!r}. "
            f"Must be one of {VALID_AGENT_MODES}."
        )
    cfg = load_raw_config()
    workflow_cfg = cfg.setdefault("workflow", {})
    workflow_cfg["default_mode"] = mode
    workflow_cfg["enabled"] = True
    save_raw_config(cfg)


def get_agent_mode() -> str:
    """Return the currently-configured agent mode, defaulting to ``"single"``."""
    cfg = load_raw_config()
    workflow_cfg = cfg.get("workflow") or {}
    mode = workflow_cfg.get("default_mode", "single")
    if mode not in VALID_AGENT_MODES:
        return "single"
    return str(mode)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _ensure_profiles_list(cfg: dict[str, Any]) -> list[dict[str, Any]]:
    """Return the profiles list, creating & seeding it from chat_model on first access."""
    models = cfg.setdefault("models", {})
    profiles = models.get("profiles")
    if isinstance(profiles, list) and profiles:
        return profiles

    seeded: list[dict[str, Any]] = []
    chat_model = models.get("chat_model")
    if isinstance(chat_model, dict) and chat_model.get("model"):
        seeded.append(
            _normalize_profile(
                {
                    "name": f"{chat_model.get('type', 'model')}:{chat_model['model']}",
                    **chat_model,
                }
            )
        )
    models["profiles"] = seeded
    return seeded


_REQUIRED_PROFILE_FIELDS = ("name", "type", "model", "api_key")


def _validate_profile(profile: dict[str, Any]) -> None:
    missing = [k for k in _REQUIRED_PROFILE_FIELDS if not profile.get(k)]
    if missing:
        raise ValueError(
            f"Model profile missing required fields: {missing}. "
            f"Required: {_REQUIRED_PROFILE_FIELDS}."
        )
    if profile["type"] not in ("deepseek", "kimi", "doubao", "openai"):
        raise ValueError(
            f"Invalid model type: {profile['type']!r}. "
            f"Must be one of deepseek|kimi|doubao|openai."
        )


def _normalize_profile(profile: dict[str, Any]) -> dict[str, Any]:
    """Return a shallow-copied profile with consistent field ordering."""
    ordered: dict[str, Any] = {"name": profile["name"]}
    for key in _CHAT_MODEL_FIELDS:
        if key in profile:
            ordered[key] = profile[key]
    # Preserve any extra fields the user added (e.g. custom headers).
    for key, value in profile.items():
        if key not in ordered and key != "name":
            ordered[key] = value
    return ordered
