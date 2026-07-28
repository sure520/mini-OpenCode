"""Tests for the code_search tool (Phase 3.3)."""

from __future__ import annotations

from pathlib import Path

from mini_opencode.tools.fs.code_search import search_code


def test_finds_known_symbol_and_ranks_definition_first(tmp_path: Path) -> None:
    """A known symbol's definition ranks first in a temp project."""
    (tmp_path / "a.py").write_text(
        "import os\n\n\ndef helper():\n    return compute_widget()\n",
        encoding="utf-8",
    )
    (tmp_path / "b.py").write_text(
        "def compute_widget():\n    return 42\n\n\nclass Widget:\n    pass\n",
        encoding="utf-8",
    )
    hits = search_code("compute_widget", path=str(tmp_path), top_k=5)
    assert hits, "expected at least one hit"
    # The definition line should rank first (definition boost).
    top = hits[0]
    assert "def compute_widget" in top.text
    assert top.file.endswith("b.py")


def test_no_match_returns_empty(tmp_path: Path) -> None:
    (tmp_path / "a.py").write_text("x = 1\n", encoding="utf-8")
    hits = search_code("nonexistent_symbol_xyz", path=str(tmp_path), top_k=5)
    assert hits == []


def test_repo_create_coding_agent_ranks_first() -> None:
    """On this repo, 'create_coding_agent' surfaces coding_agent.py first."""
    src = Path(__file__).resolve().parents[1] / "src" / "mini_opencode" / "agents"
    hits = search_code("create_coding_agent", path=str(src), top_k=5)
    assert hits
    assert Path(hits[0].file).name == "coding_agent.py"
    assert "create_coding_agent" in hits[0].text
