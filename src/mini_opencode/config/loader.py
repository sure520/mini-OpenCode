"""Layered configuration loading — YAML/TOML formats with deep merge.

分层优先级（从低到高）：
1. 用户级配置（``~/.mini-opencode/config.yaml|toml``）
2. 项目级配置（``./config.yaml|toml`` 或 ``MINI_OPENCODE_CONFIG`` 指定）
3. 环境变量（``MINI_OPENCODE_`` 前缀，``__`` 分隔嵌套键）
4. 运行时覆盖（CLI 参数等，由调用方传入）
"""

from __future__ import annotations

import os
import tomllib
from pathlib import Path
from typing import Any

import yaml

SUPPORTED_FORMATS = {".yaml", ".yml", ".toml"}

# MINI_OPENCODE_CONFIG 是配置文件路径指令，不作为配置键解析
_RESERVED_ENV_KEYS = {"CONFIG"}
ENV_PREFIX = "MINI_OPENCODE_"


def load_config_file(path: Path) -> dict[str, Any]:
    """Load a single config file, dispatching on suffix (YAML or TOML).

    Raises:
        ValueError: If the suffix is not a supported config format.
    """
    suffix = path.suffix.lower()
    if suffix == ".toml":
        with open(path, "rb") as f:
            return tomllib.load(f)
    if suffix in (".yaml", ".yml"):
        with open(path, encoding="utf-8") as f:
            data = yaml.safe_load(f)
            return data if isinstance(data, dict) else {}
    raise ValueError(f"Unsupported config format: {suffix}")


def deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    """Recursively merge two dicts; ``override`` wins on scalar/list conflicts."""
    result = base.copy()
    for key, value in override.items():
        if key in result and isinstance(result[key], dict) and isinstance(value, dict):
            result[key] = deep_merge(result[key], value)
        else:
            result[key] = value
    return result


class ConfigMerger:
    """分层配置合并器 — priority 越高越优先。"""

    def __init__(self) -> None:
        self._layers: list[tuple[int, dict[str, Any]]] = []

    def add_layer(self, config: dict[str, Any], priority: int) -> None:
        self._layers.append((priority, config))

    def merge(self) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for _, layer in sorted(self._layers, key=lambda x: x[0]):
            result = deep_merge(result, layer)
        return result


def find_config_file(directory: Path, stem: str = "config") -> Path | None:
    """Return the first existing config file in ``directory`` (yaml > yml > toml)."""
    for suffix in (".yaml", ".yml", ".toml"):
        candidate = directory / f"{stem}{suffix}"
        if candidate.exists():
            return candidate
    return None


def _parse_env_value(raw: str) -> Any:
    """Parse an env-var value with YAML scalar semantics (bool/int/float/str)."""
    try:
        return yaml.safe_load(raw)
    except yaml.YAMLError:
        return raw


def load_env_overrides(environ: dict[str, str] | None = None) -> dict[str, Any]:
    """Build a config layer from ``MINI_OPENCODE_``-prefixed environment variables.

    ``__`` separates nesting levels: ``MINI_OPENCODE_AGENT__PERMISSION_MODE``
    maps to ``agent.permission_mode``. Values are parsed as YAML scalars.
    """
    env = environ if environ is not None else dict(os.environ)
    result: dict[str, Any] = {}
    for key, raw in env.items():
        if not key.startswith(ENV_PREFIX):
            continue
        remainder = key[len(ENV_PREFIX):]
        if remainder in _RESERVED_ENV_KEYS or not remainder:
            continue
        parts = [p.lower() for p in remainder.split("__") if p]
        if not parts:
            continue
        node = result
        for part in parts[:-1]:
            node = node.setdefault(part, {})
            if not isinstance(node, dict):
                break
        else:
            node[parts[-1]] = _parse_env_value(raw)
    return result


def user_config_dir() -> Path:
    """Return the user-level config directory (``~/.mini-opencode``)."""
    return Path.home() / ".mini-opencode"


def build_layered_config(
    project_config: dict[str, Any],
    *,
    user_dir: Path | None = None,
    environ: dict[str, str] | None = None,
    runtime_overrides: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Merge all config layers around an already-loaded project config.

    Args:
        project_config: The project-level config dict (already env-expanded).
        user_dir: User config directory override (defaults to ``~/.mini-opencode``).
        environ: Environment mapping override (defaults to ``os.environ``).
        runtime_overrides: Highest-priority runtime layer (CLI args).
    """
    merger = ConfigMerger()

    directory = user_dir if user_dir is not None else user_config_dir()
    user_file = find_config_file(directory) if directory.exists() else None
    if user_file is not None:
        merger.add_layer(load_config_file(user_file), priority=10)

    merger.add_layer(project_config, priority=20)
    merger.add_layer(load_env_overrides(environ), priority=30)
    if runtime_overrides:
        merger.add_layer(runtime_overrides, priority=40)
    return merger.merge()
