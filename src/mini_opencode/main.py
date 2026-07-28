"""
Main entry point for the mini-OpenCode application.
"""

import os
import sys
import warnings

os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "true")


def _patch_qdrant_del() -> None:
    """Monkey-patch QdrantClient.__del__ to survive Python shutdown."""
    try:
        from qdrant_client import QdrantClient
        _orig_del = QdrantClient.__del__  # type: ignore[attr-defined]
        def _safe_del(self: object) -> None:
            try:
                _orig_del(self)
            except Exception:
                pass
        QdrantClient.__del__ = _safe_del  # type: ignore[attr-defined]
    except Exception:
        pass

_patch_qdrant_del()

from .logging_config import configure_project_log_dir, get_logger  # noqa: F401, I001, isort: skip

# langchain_core registers default-show filters for its own warning types;
# override them before any langgraph import that emits those warnings.
try:
    from langchain_core._api.deprecation import LangChainPendingDeprecationWarning
    warnings.filterwarnings("ignore", category=LangChainPendingDeprecationWarning)
except ImportError:
    pass

import argparse
from importlib.metadata import version
from pathlib import Path

from .cli import ConsoleApp
from .project import project


def _build_parser() -> argparse.ArgumentParser:
    """Build the CLI argument parser.

    Returns:
        Configured ArgumentParser for mini-OpenCode.
    """
    parser = argparse.ArgumentParser(
        prog="python -m mini_opencode",
        description=(
            "mini-OpenCode — A lightweight AI Coding Agent with TUI interface. "
            "Launch the agent in a target project directory to explore, plan, "
            "and generate code interactively."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            "  python -m mini_opencode /path/to/project\n"
            "  python -m mini_opencode .               # current directory\n"
            "  python -m mini_opencode --version\n"
        ),
    )
    parser.add_argument(
        "directory",
        nargs="?",
        type=Path,
        default=None,
        help=(
            "Target project directory. Defaults to the current working "
            "directory if omitted."
        ),
    )
    parser.add_argument(
        "--version",
        "-V",
        action="store_true",
        default=False,
        help="Show version information and exit.",
    )
    return parser


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse command-line arguments.

    Args:
        argv: Command-line arguments. If None, uses sys.argv[1:].

    Returns:
        Parsed arguments namespace.
    """
    return _build_parser().parse_args(argv)


def main() -> None:
    """
    Main execution function for mini-OpenCode.

    Parses command line arguments to set the project root directory.
    Exits early for informational flags (--version, --help).
    """
    args = parse_args()

    # Handle --version flag (exit before TUI launch)
    if args.version:
        try:
            pkg_version = version("mini-opencode")
        except Exception:
            pkg_version = "unknown"
        print(f"mini-OpenCode v{pkg_version}")
        return

    # Determine target directory
    if args.directory is not None:
        new_root = args.directory.resolve()
    else:
        new_root = Path.cwd()

    # Validate: must exist
    if not new_root.exists():
        print(f"Error: Path does not exist: {new_root}", file=sys.stderr)
        print(file=sys.stderr)
        print(
            "Usage: python -m mini_opencode <directory>\n"
            "  <directory> must be an existing directory.\n"
            "  Run 'python -m mini_opencode --help' for more information.",
            file=sys.stderr,
        )
        sys.exit(1)

    # Validate: must be a directory
    if not new_root.is_dir():
        print(
            f"Error: Path is not a directory: {new_root}",
            file=sys.stderr,
        )
        sys.exit(1)

    # Set project root
    try:
        project.root_dir = new_root
        print(f"Project root set to: {project.root_dir}")
    except (FileNotFoundError, NotADirectoryError) as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)

    # 配置项目专属日志目录（隔离不同项目的日志）
    configure_project_log_dir(project.root_dir)

    app = ConsoleApp()
    app.run()
