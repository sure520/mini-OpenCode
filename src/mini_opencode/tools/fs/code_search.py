"""Code-level semantic-ish search tool.

Goes beyond a raw ``grep``: it recalls candidate lines with ripgrep, then ranks
them by relevance to the query using lexical overlap plus a strong boost for
symbol *definitions* (``def`` / ``class``) whose name matches a query term. The
result is a ranked ``file:line`` list with snippets and scores — closer to
"where is X defined/used" than a flat pattern dump.
"""

from __future__ import annotations

import json
import re
import subprocess
from dataclasses import dataclass

from langchain.tools import ToolRuntime, tool

from mini_opencode.services.retrieval.reranker import lexical_overlap_score
from mini_opencode.tools.reminders import generate_reminders

from .ignore import DEFAULT_IGNORE_PATTERNS

_TOKEN_RE = re.compile(r"[A-Za-z0-9_]+")
_DEF_RE = re.compile(r"\b(def|class)\s+\w+")
_MAX_MATCHES = 800


@dataclass
class CodeHit:
    """A single ranked code-search hit.

    Attributes:
        file: File path containing the match.
        line: 1-based line number.
        text: The matched line (stripped).
        score: Relevance score (higher is better).
    """

    file: str
    line: int
    text: str
    score: float


def _keywords(query: str) -> list[str]:
    """Salient identifier-like tokens from the query."""
    return [t for t in _TOKEN_RE.findall(query or "") if len(t) > 1]


def _run_ripgrep(keywords: list[str], path: str) -> list[tuple[str, int, str]]:
    """Recall candidate lines via ripgrep JSON output.

    Args:
        keywords: Query keywords (OR-matched).
        path: Directory or file to search.

    Returns:
        ``(file, line_number, text)`` tuples (raw candidates).
    """
    if not keywords:
        return []
    cmd = ["rg", "--json", "-i"]
    for ignore in DEFAULT_IGNORE_PATTERNS:
        cmd.extend(["--glob", f"!{ignore}"])
    for kw in keywords:
        cmd.extend(["-e", re.escape(kw)])
    cmd.append(path)

    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
    except FileNotFoundError:
        return []

    hits: list[tuple[str, int, str]] = []
    for raw in result.stdout.splitlines():
        if len(hits) >= _MAX_MATCHES:
            break
        try:
            obj = json.loads(raw)
        except (ValueError, TypeError):
            continue
        if obj.get("type") != "match":
            continue
        data = obj.get("data", {})
        file = data.get("path", {}).get("text", "")
        line_no = data.get("line_number", 0)
        text = (data.get("lines", {}).get("text", "") or "").rstrip("\n")
        if file and text:
            hits.append((file, int(line_no), text))
    return hits


def _score(query: str, keywords: list[str], text: str) -> float:
    """Relevance score: lexical overlap + definition boost."""
    base = lexical_overlap_score(query, text)
    if _DEF_RE.search(text):
        for kw in keywords:
            if re.search(rf"\b(def|class)\s+\w*{re.escape(kw)}\w*", text, re.IGNORECASE):
                return base + 1.0  # strong boost: a matching symbol definition
        base += 0.1  # mild boost: some definition
    return base


def search_code(query: str, path: str | None = None, top_k: int = 10) -> list[CodeHit]:
    """Search code and return ranked hits (pure function, test-friendly).

    Args:
        query: Natural-language or symbol query.
        path: Directory/file to search (defaults to the current directory).
        top_k: Maximum number of hits to return.

    Returns:
        Ranked :class:`CodeHit` list (best first).
    """
    keywords = _keywords(query)
    search_path = path or "."
    raw = _run_ripgrep(keywords, search_path)
    hits = [
        CodeHit(file=f, line=ln, text=t.strip(), score=_score(query, keywords, t))
        for f, ln, t in raw
    ]
    hits.sort(key=lambda h: h.score, reverse=True)
    return hits[:top_k]


@tool("code_search")
def code_search_tool(
    runtime: ToolRuntime,
    query: str,
    path: str | None = None,
    top_k: int = 10,
) -> str:
    """Search the codebase for where a symbol/concept is defined or used.

    Prefer this over raw grep when you want the *most relevant* code locations:
    it ranks results by relevance and surfaces symbol definitions
    (``def``/``class``) first.

    Args:
        query: What to look for (e.g. a function name, class, or concept).
        path: Directory or file to search. Defaults to the current directory.
        top_k: Maximum number of ranked results to return.

    Returns:
        A ranked list of ``file:line`` locations with code snippets.
    """
    reminders = generate_reminders(runtime)
    hits = search_code(query, path, top_k)
    if not hits:
        return f"No code matches found for '{query}'.{reminders}"
    lines = [f"Top {len(hits)} code matches for '{query}':\n"]
    for hit in hits:
        lines.append(f"{hit.file}:{hit.line}  (score={hit.score:.2f})")
        lines.append(f"    {hit.text}")
    return "\n".join(lines) + reminders
