"""Tests for Reciprocal Rank Fusion (Phase 3.1)."""

from __future__ import annotations

from mini_opencode.services.retrieval.fusion import (
    Candidate,
    reciprocal_rank_fusion,
)


def _c(doc_id: str, source: str, score: float = 0.0) -> Candidate:
    return Candidate(content=f"content-{doc_id}", source=source, score=score, doc_id=doc_id)


def test_empty_input_returns_empty() -> None:
    assert reciprocal_rank_fusion([]) == []
    assert reciprocal_rank_fusion([[], []]) == []


def test_doc_in_multiple_lists_ranks_first() -> None:
    """A candidate recalled by both retrievers outranks single-list ones."""
    bm25 = [_c("A", "bm25"), _c("B", "bm25"), _c("C", "bm25")]
    vector = [_c("B", "vector"), _c("D", "vector"), _c("A", "vector")]
    fused = reciprocal_rank_fusion([bm25, vector], k=60)
    ids = [c.doc_id for c in fused]
    # A (ranks 0 & 2) and B (ranks 1 & 0) appear in both -> top two.
    assert set(ids[:2]) == {"A", "B"}
    assert set(ids) == {"A", "B", "C", "D"}


def test_rrf_score_formula() -> None:
    """Fused score equals the sum of 1/(k+rank+1) contributions."""
    k = 60
    bm25 = [_c("A", "bm25")]  # rank 0
    vector = [_c("X", "vector"), _c("A", "vector")]  # A at rank 1
    fused = reciprocal_rank_fusion([bm25, vector], k=k)
    scores = {c.doc_id: c.score for c in fused}
    expected_a = 1.0 / (k + 0 + 1) + 1.0 / (k + 1 + 1)
    assert abs(scores["A"] - expected_a) < 1e-9
    assert abs(scores["X"] - 1.0 / (k + 0 + 1)) < 1e-9


def test_dedup_keeps_single_entry_per_doc() -> None:
    dup = [_c("A", "bm25"), _c("A", "bm25")]
    fused = reciprocal_rank_fusion([dup])
    assert len([c for c in fused if c.doc_id == "A"]) == 1
