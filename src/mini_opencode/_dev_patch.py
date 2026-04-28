"""运行时补丁：修复 uvicorn WatchFilesReload 忽略 watch_filter 的问题。

uvicorn 在 watchfilesreload.py 中创建了 FileFilter 但硬编码传 watch_filter=None，
导致 .langgraph_ignore 和 reload_excludes 配置完全被忽略。

本补丁拦截 uvicorn 的 watch() 调用，注入过滤规则排除 .langgraph_api/ 等运行时文件。
在 langgraph dev 启动前通过 python -c 预先导入本模块即可生效。
"""
import builtins
import sys
from pathlib import Path

_original_import = builtins.__import__

# 需要拦截的模块全限定名
_TARGET_MODULE = "uvicorn.supervisors.watchfilesreload"


def _patch_import(name, *args, **kwargs):
    """拦截导入，当目标子模块加载完成后注入过滤补丁。

    __import__ 返回的是顶层包而非子模块，因此需要在导入完成后
    通过 sys.modules 获取实际子模块进行补丁。
    """
    module = _original_import(name, *args, **kwargs)
    if name == _TARGET_MODULE:
        actual_module = sys.modules.get(name)
        if actual_module is not None:
            _apply_watch_patch(actual_module)
    return module


def _apply_watch_patch(module):
    """补丁 uvicorn 的 watchfiles 调用，注入文件过滤规则。"""
    if getattr(module, "_langgraph_dev_patched", False):
        return
    module._langgraph_dev_patched = True

    original_watch = module.watch

    def patched_watch(*dirs, watch_filter=None, **kwargs):
        if watch_filter is None:
            from watchfiles.filters import BaseFilter

            IGNORE_DIRS = frozenset(
                {
                    ".langgraph_api",
                    ".git",
                    "__pycache__",
                    ".mypy_cache",
                    ".pytest_cache",
                    ".ruff_cache",
                    ".venv",
                    "node_modules",
                    ".next",
                    ".qoder",
                    ".trae",
                }
            )
            IGNORE_SUFFIXES = frozenset({".pyc", ".pyo", ".pckl"})

            class DevIgnoreFilter(BaseFilter):
                def __call__(self, change, path_str: str) -> bool:
                    path = Path(path_str)
                    for part in path.parts:
                        if part in IGNORE_DIRS:
                            return False
                    if path.suffix in IGNORE_SUFFIXES:
                        return False
                    return True

            watch_filter = DevIgnoreFilter()

        return original_watch(*dirs, watch_filter=watch_filter, **kwargs)

    module.watch = patched_watch


# 关键：在模块导入时立即替换 __import__，这样后续所有 import 都会被拦截
builtins.__import__ = _patch_import
