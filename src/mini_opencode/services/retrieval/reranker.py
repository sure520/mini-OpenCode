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


def query_coverage_score(query: str, content: str) -> float:
    """Fraction of query tokens present in the content, in [0, 1].

    Unlike Jaccard, this does not penalise long documents (code chunks), so a
    relevant-but-verbose passage is not out-scored by a short off-topic one.
    """
    q = _tokens(query)
    if not q:
        return 0.0
    c = _tokens(content)
    return len(q & c) / len(q)


class Reranker:
    """Re-rank candidates by blending fusion rank with query relevance."""

    def __init__(
        self,
        *,
        enabled: bool = True,
        scorer: Scorer | None = None,
        boost: float = 1.0,
    ) -> None:
        """Initialise the reranker.

        Args:
            enabled: When ``False``, :meth:`rerank` just truncates to ``top_k``.
            scorer: Relevance scorer in [0, 1]; defaults to
                :func:`query_coverage_score` (length-robust).
            boost: Weight of the relevance score relative to the fusion-rank
                prior. The fused order is preserved as a prior and strong lexical
                matches are promoted, rather than discarding retrieval evidence.
        """
        self.enabled = enabled
        self.scorer = scorer or query_coverage_score
        self.boost = boost

    def rerank(
        self, query: str, candidates: list[Candidate], top_k: int = 5
    ) -> list[Candidate]:
        """Return the ``top_k`` candidates re-ordered by a blended score.

        The blended score is ``rank_prior + boost * relevance`` where
        ``rank_prior`` decreases with the candidate's fused position, so a
        confident retrieval result is only overtaken by a clearly more relevant
        one.

        Args:
            query: The original query.
            candidates: Fused candidates to re-rank (best-first).
            top_k: Number of candidates to keep.

        Returns:
            The re-ranked, truncated candidate list.
        """
        if not candidates:
            return []
        if not self.enabled:
            return candidates[:top_k]
        n = len(candidates)
        scored = [
            (
                (n - index) / n + self.boost * self.scorer(query, cand.content),
                index,
                cand,
            )
            for index, cand in enumerate(candidates)
        ]
        scored.sort(key=lambda item: (-item[0], item[1]))
        return [cand for _, _, cand in scored[:top_k]]
