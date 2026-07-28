"""Reciprocal Rank Fusion (RRF) for multi-retriever result merging.

RRF fuses several ranked candidate lists (e.g. BM25 + vector) into one ranking
without needing to normalise heterogeneous scores. Each candidate accrues
``1 / (k + rank)`` from every list it appears in; candidates recalled by
multiple retrievers therefore rise to the top. This is the standard, robust
way to combine lexical and semantic retrieval.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Candidate:
    """A single retrieval candidate.

    Attributes:
        content: The candidate text (also the fusion/dedup key).
        source: Which retriever produced it (e.g. ``"bm25"``, ``"vector"``).
        score: The retriever's raw score (used only as a tie-breaker).
        doc_id: Optional stable identifier for evaluation/metrics.
    """

    content: str
    source: str
    score: float = 0.0
    doc_id: str | None = None


def reciprocal_rank_fusion(
    ranked_lists: list[list[Candidate]], k: int = 60
) -> list[Candidate]:
    """Fuse ranked candidate lists via Reciprocal Rank Fusion.

    Args:
        ranked_lists: One ranked list per retriever (best first).
        k: RRF constant; larger values flatten the contribution of rank.

    Returns:
        A single list of de-duplicated candidates ordered by fused score
        (highest first). Returns ``[]`` for empty input.
    """
    aggregated: dict[str, float] = {}
    best: dict[str, Candidate] = {}
    for ranked in ranked_lists:
        for rank, cand in enumerate(ranked):
            key = _fusion_key(cand)
            aggregated[key] = aggregated.get(key, 0.0) + 1.0 / (k + rank + 1)
            if key not in best or cand.score > best[key].score:
                best[key] = cand

    ordered = sorted(aggregated.items(), key=lambda kv: kv[1], reverse=True)
    return [
        Candidate(
            content=best[key].content,
            source=best[key].source,
            score=fused_score,
            doc_id=best[key].doc_id,
        )
        for key, fused_score in ordered
    ]


def _fusion_key(cand: Candidate) -> str:
    """Return the identity key used for fusion/dedup (doc_id if present)."""
    if cand.doc_id:
        return cand.doc_id
    return cand.content.strip()
