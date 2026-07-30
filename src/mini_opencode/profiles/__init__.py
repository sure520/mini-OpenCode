"""Profile 公共基础设施 — key 校验与（P2）entry points 引导。

独立于 ``agents`` / ``models`` 包，避免 Profile 注册模块间的循环导入
（对齐 deepagents ``profiles/_keys.py`` 的组织方式）。
"""

from mini_opencode.profiles.keys import validate_profile_key

__all__ = [
    "validate_profile_key",
    "initialize_profiles",
    "load_profiles_from_entrypoints",
    "register_builtin_profiles",
]


def __getattr__(name: str):  # noqa: ANN202 — module-level lazy re-export
    # Lazy import avoids a cycle: discovery imports agents.profile / models,
    # which (transitively) import this package during their own import.
    if name in {
        "initialize_profiles",
        "load_profiles_from_entrypoints",
        "register_builtin_profiles",
    }:
        from mini_opencode.profiles import discovery

        return getattr(discovery, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
