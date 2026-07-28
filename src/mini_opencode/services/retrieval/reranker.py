"""Second-stage reranking of fused candidates.

After RRF fuses multiple retrievers, a reranker re-scores the top candidates
against the query for precision. The default scorer is a dependency-free
lexical-overlap heuristic (token Jaccard) so reranking runs offline and
deterministically (ideal for evaluation); a cross-encoder or LLM scorer can be
injected for production-grade precision.
"""

from __future__ import annotations

import re
from typing import Callable

from mini_opencode.services.retrieval.fusion import Candidate

_TOKEN_RE = re.compile(r"[A-Za-z0-9_]+|[\u4e00-\u9fff]+")

# A scorer maps (query, content) -> relevance in [0, 1].
Scorer = Callable[[str, str], float]


def _tokens(text: str) -> set[str]:
    return set(_TOKEN_RE.findall((text or "").lower()))


def lexical_overlap_score(query: str, content: str) -> float:
    """Token Jaccard overlap between query and content in [0, 1]."""
    q = _tokens(query)
    c = _tokens(content)
    if not q or not c:
        return 0.0
    inter = len(q & c)
    union = len(q | c)
    return inter / union if union else 0.0


class Reranker:
    """Re-rank candidates by a relevance scorer and truncate to ``top_k``."""

    def __init__(self, *, enabled: bool = True, scorer: Scorer | None = None) -> None:
        """Initialise the reranker.

        Args:
            enabled: When ``False``, :meth:`rerank` just truncates to ``top_k``.
            scorer: Relevance scorer; defaults to :func:`lexical_overlap_score`.
        """
        self.enabled = enabled
        self.scorer = scorer or lexical_overlap_score

    def rerank(
        self, query: str, candidates: list[Candidate], top_k: int = 5
    ) -> list[Candidate]:
        """Return the ``top_k`` candidates re-ordered by relevance.

        Args:
            query: The original query.
            candidates: Fused candidates to re-rank.
            top_k: Number of candidates to keep.

        Returns:
            The re-ranked, truncated candidate list.
        """
        if not candidates:
            return []
        if not self.enabled:
            return candidates[:top_k]
        scored = sorted(
            candidates,
            key=lambda c: self.scorer(query, c.content),
            reverse=True,
        )
        return scored[:top_k]
