"""Fuzzy file picker modal screen.

Triggered when the user types `@` in the chat input. Lets them filter the
project's files with substring + sequence-similarity scoring and insert
the chosen path back at the cursor.
"""

from __future__ import annotations

import difflib
from pathlib import Path

from textual import on
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.screen import ModalScreen
from textual.widgets import Input, OptionList
from textual.widgets.option_list import Option

from mini_opencode.project import project

# Directory names we always want to skip when scanning the project.
_SKIP_DIRS = {
    ".git",
    ".venv",
    "venv",
    "node_modules",
    "__pycache__",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".next",
    ".langgraph_api",
    "dist",
    "build",
    ".idea",
    ".vscode",
    ".qoder",
}

# Hard limit so a huge repo doesn't freeze the picker.
_MAX_FILES = 5000
_MAX_RESULTS = 50


class FuzzyFilePicker(ModalScreen[str]):
    """Modal that returns a relative file path (or None on cancel)."""

    BINDINGS = [
        Binding("escape", "dismiss_picker", "Cancel", priority=True),
    ]

    DEFAULT_CSS = """
    FuzzyFilePicker {
        align: center middle;
    }

    FuzzyFilePicker > #picker-box {
        width: 80%;
        max-width: 100;
        height: 60%;
        border: thick $primary;
        background: $panel;
        padding: 1 2;
    }

    FuzzyFilePicker #picker-input {
        height: 3;
        margin-bottom: 1;
    }

    FuzzyFilePicker #picker-results {
        height: 1fr;
    }
    """

    def __init__(self, root: Path | None = None) -> None:
        super().__init__()
        self._root = Path(root) if root else Path(project.root_dir)
        self._all_files: list[str] = []

    def compose(self) -> ComposeResult:
        with Vertical(id="picker-box"):
            yield Input(placeholder="Type to filter files...", id="picker-input")
            yield OptionList(id="picker-results")

    def on_mount(self) -> None:
        self._all_files = self._collect_files()
        self._refresh_results("")
        self.query_one("#picker-input", Input).focus()

    def _collect_files(self) -> list[str]:
        results: list[str] = []
        root = self._root
        try:
            for path in self._iter_files(root):
                rel = path.relative_to(root).as_posix()
                results.append(rel)
                if len(results) >= _MAX_FILES:
                    break
        except OSError:
            pass
        return results

    def _iter_files(self, root: Path):
        # Manual walk so we can prune skipped directories.
        stack = [root]
        while stack:
            current = stack.pop()
            try:
                entries = list(current.iterdir())
            except OSError:
                continue
            for entry in entries:
                if entry.is_dir():
                    if entry.name in _SKIP_DIRS:
                        continue
                    stack.append(entry)
                else:
                    yield entry

    @on(Input.Changed, "#picker-input")
    def on_input_changed(self, event: Input.Changed) -> None:
        self._refresh_results(event.value)

    @on(Input.Submitted, "#picker-input")
    def on_input_submitted(self, event: Input.Submitted) -> None:
        results = self.query_one("#picker-results", OptionList)
        if results.option_count == 0:
            return
        # If the user hasn't moved into the list, take the top match.
        highlighted = results.highlighted if results.highlighted is not None else 0
        option = results.get_option_at_index(highlighted)
        self._select_option(option)

    @on(OptionList.OptionSelected, "#picker-results")
    def on_option_selected(self, event: OptionList.OptionSelected) -> None:
        self._select_option(event.option)

    def _select_option(self, option: Option) -> None:
        path = option.id or str(option.prompt)
        self.dismiss(path)

    def action_dismiss_picker(self) -> None:
        self.dismiss(None)

    def _refresh_results(self, query: str) -> None:
        results = self.query_one("#picker-results", OptionList)
        results.clear_options()
        scored = self._score(query)
        for path in scored[:_MAX_RESULTS]:
            results.add_option(Option(path, id=path))
        if scored:
            results.highlighted = 0

    def _score(self, query: str) -> list[str]:
        query = query.strip()
        if not query:
            # Show files alphabetically when no query.
            return sorted(self._all_files)[:_MAX_RESULTS]

        ql = query.lower()
        scored: list[tuple[float, str]] = []
        for path in self._all_files:
            pl = path.lower()
            score = 0.0
            # Substring hit on basename is the strongest signal.
            base = pl.rsplit("/", 1)[-1]
            if ql in base:
                score += 100 - base.index(ql)
            elif ql in pl:
                score += 50 - pl.index(ql) * 0.1
            else:
                # Fall back to ratio so partial matches still rank.
                ratio = difflib.SequenceMatcher(None, ql, base).ratio()
                if ratio < 0.3:
                    continue
                score += ratio * 30
            # Penalize deeper paths slightly to prefer top-level files.
            score -= path.count("/") * 0.5
            scored.append((score, path))

        scored.sort(key=lambda t: (-t[0], t[1]))
        return [p for _, p in scored]
