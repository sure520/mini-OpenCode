"""Tests for the hybrid retriever + reranker + query transform (Phase 3.2)."""

from __future__ import annotations

from mini_opencode.services.retrieval import (
    BM25Retriever,
    Candidate,
    HybridRetriever,
    QueryTransformer,
    Reranker,
)

_CORPUS = [
    ("d1", "python function to read a file from disk"),
    ("d2", "how to write bytes to a socket in python"),
    ("d3", "sorting algorithms quicksort and mergesort"),
    ("d4", "read a csv file and parse rows into records"),
    ("d5", "database connection pooling best practices"),
]


def _mock_vector(hits: dict[str, list[str]]):
    """Build a mock vector retriever from a query->doc_ids mapping."""

    def _retrieve(query: str, k: int) -> list[Candidate]:
        ids = hits.get(query, [])
        return [
            Candidate(content=f"vec-{i}", source="vector", score=1.0 - idx * 0.1, doc_id=i)
            for idx, i in enumerate(ids[:k])
        ]

    return _retrieve


def test_single_retriever_no_fusion() -> None:
    bm25 = BM25Retriever(_CORPUS)
    hr = HybridRetriever({"bm25": bm25}, hybrid=False, rerank=False, top_k=3)
    results = hr.retrieve("read a file", k=3)
    assert results
    assert len(results) <= 3
    assert all(c.source == "bm25" for c in results)


def test_hybrid_fuses_two_retrievers() -> None:
    bm25 = BM25Retriever(_CORPUS)
    vector = _mock_vector({"read a file": ["d4", "d1"]})
    hr = HybridRetriever(
        {"bm25": bm25, "vector": vector},
        hybrid=True,
        rerank=False,
        top_k=5,
    )
    results = hr.retrieve("read a file", k=5)
    ids = [c.doc_id for c in results]
    # d1 and d4 are recalled by both lexical + vector -> should surface.
    assert "d1" in ids
    assert "d4" in ids


def test_top_k_truncation_and_dedup() -> None:
    bm25 = BM25Retriever(_CORPUS)
    vector = _mock_vector({"file": ["d1", "d4"]})
    hr = HybridRetriever({"bm25": bm25, "vector": vector}, hybrid=True, top_k=2)
    results = hr.retrieve("file", k=2)
    assert len(results) <= 2
    ids = [c.doc_id for c in results]
    assert len(ids) == len(set(ids))  # no duplicates


def test_reranker_orders_by_relevance() -> None:
    cands = [
        Candidate(content="unrelated database pooling", source="x", doc_id="a"),
        Candidate(content="read a file from disk in python", source="x", doc_id="b"),
    ]
    ranked = Reranker(enabled=True).rerank("read a file", cands, top_k=2)
    assert ranked[0].doc_id == "b"


def test_query_transform_expands_variants() -> None:
    qt = QueryTransformer(enabled=True)
    variants = qt.transform("how do I read a file")
    assert variants[0] == "how do I read a file"
    # keyword expansion drops stopwords -> a distinct variant is produced.
    assert len(variants) >= 2


def test_query_transform_disabled_returns_single() -> None:
    qt = QueryTransformer(enabled=False)
    assert qt.transform("anything") == ["anything"]
