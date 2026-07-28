#!/usr/bin/env python3
"""Pillar-3 (Retrieval) ablation — BM25 vs vector vs hybrid-RRF vs +rerank.

Runs fully offline against ``datasets/pillars/retrieval_corpus.json``. It
compares four retrieval variants and reports Recall@5, MRR, and nDCG@10:

    - ``bm25_only``          : lexical BM25 baseline
    - ``vector_only``        : a dependency-free char-trigram cosine proxy
    - ``hybrid_rrf``         : BM25 + vector fused with Reciprocal Rank Fusion
    - ``hybrid_rrf_rerank``  : hybrid + lexical-overlap reranking

The vector proxy is complementary to BM25 (it matches morphological variants
such as *authenticate*/*authentication* that exact-token BM25 misses), so the
fusion recovers recall that lexical search alone leaves on the table.

Usage::

    python -m evaluation.scripts.eval_retrieval

Threshold: hybrid_rrf_rerank Recall@5 >= bm25_only Recall@5 * 1.15.
"""

from __future__ import annotations

import json
import math
import re
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any

from mini_opencode.services.retrieval import (
    BM25Retriever,
    Candidate,
    HybridRetriever,
    Reranker,
)

_DATASET = Path("evaluation/datasets/pillars/retrieval_corpus.json")
_OUT_DIR = Path("evaluation_results/pillars")
_RELATIVE_GAIN_THRESHOLD = 0.15


# --- Char-trigram cosine retriever (offline dense proxy) ------------------


def _trigrams(text: str) -> Counter[str]:
    cleaned = re.sub(r"\s+", " ", (text or "").lower())
    grams = [cleaned[i : i + 3] for i in range(max(len(cleaned) - 2, 0))]
    return Counter(grams)


def _cosine(a: Counter[str], b: Counter[str]) -> float:
    if not a or not b:
        return 0.0
    common = set(a) & set(b)
    dot = sum(a[t] * b[t] for t in common)
    na = math.sqrt(sum(v * v for v in a.values()))
    nb = math.sqrt(sum(v * v for v in b.values()))
    return dot / (na * nb) if na and nb else 0.0


class TrigramRetriever:
    """A dependency-free semantic-proxy retriever via char-trigram cosine."""

    def __init__(self, documents: list[tuple[str, str]], source: str = "vector") -> None:
        self.source = source
        self.contents = {doc_id: content for doc_id, content in documents}
        self._vecs = {doc_id: _trigrams(content) for doc_id, content in documents}

    def __call__(self, query: str, k: int) -> list[Candidate]:
        qv = _trigrams(query)
        scored = [
            (self._cosine_or_zero(qv, doc_id), doc_id) for doc_id in self.contents
        ]
        scored = [(s, d) for s, d in scored if s > 0.0]
        scored.sort(key=lambda x: x[0], reverse=True)
        return [
            Candidate(content=self.contents[d], source=self.source, score=s, doc_id=d)
            for s, d in scored[:k]
        ]

    def _cosine_or_zero(self, qv: Counter[str], doc_id: str) -> float:
        return _cosine(qv, self._vecs[doc_id])


# --- Metrics --------------------------------------------------------------


def _recall_at_k(ranked_ids: list[str], gold: set[str], k: int) -> float:
    top = ranked_ids[:k]
    hits = len(set(top) & gold)
    return hits / len(gold) if gold else 0.0


def _mrr(ranked_ids: list[str], gold: set[str]) -> float:
    for rank, doc_id in enumerate(ranked_ids, start=1):
        if doc_id in gold:
            return 1.0 / rank
    return 0.0


def _ndcg_at_k(ranked_ids: list[str], gold: set[str], k: int) -> float:
    dcg = 0.0
    for i, doc_id in enumerate(ranked_ids[:k], start=1):
        if doc_id in gold:
            dcg += 1.0 / math.log2(i + 1)
    ideal_hits = min(len(gold), k)
    idcg = sum(1.0 / math.log2(i + 1) for i in range(1, ideal_hits + 1))
    return dcg / idcg if idcg else 0.0


# --- Variant runners ------------------------------------------------------


def _ranked_ids(candidates: list[Candidate]) -> list[str]:
    ids: list[str] = []
    for cand in candidates:
        if cand.doc_id and cand.doc_id not in ids:
            ids.append(cand.doc_id)
    return ids


def _evaluate_variant(
    name: str,
    retrieve_fn: Any,
    queries: list[dict[str, Any]],
) -> dict[str, Any]:
    recalls: list[float] = []
    mrrs: list[float] = []
    ndcgs: list[float] = []
    for case in queries:
        gold = set(case["gold_ids"])
        ranked = _ranked_ids(retrieve_fn(case["query"], 10))
        recalls.append(_recall_at_k(ranked, gold, 5))
        mrrs.append(_mrr(ranked, gold))
        ndcgs.append(_ndcg_at_k(ranked, gold, 10))
    n = len(queries) or 1
    return {
        "variant": name,
        "recall@5": sum(recalls) / n,
        "mrr": sum(mrrs) / n,
        "ndcg@10": sum(ndcgs) / n,
    }


def _build_variants(
    documents: list[tuple[str, str]],
) -> dict[str, Any]:
    bm25 = BM25Retriever(documents)
    vector = TrigramRetriever(documents)
    retrievers = {"bm25": bm25, "vector": vector}

    hybrid = HybridRetriever(retrievers, hybrid=True, rerank=False, top_k=10)
    hybrid_rerank = HybridRetriever(
        retrievers, hybrid=True, rerank=True, top_k=10, reranker=Reranker(enabled=True)
    )

    return {
        "bm25_only": lambda q, k: bm25(q, k),
        "vector_only": lambda q, k: vector(q, k),
        "hybrid_rrf": lambda q, k: hybrid.retrieve(q, k),
        "hybrid_rrf_rerank": lambda q, k: hybrid_rerank.retrieve(q, k),
    }


def main() -> None:
    """Run the retrieval ablation and persist the comparison table."""
    data = json.loads(_DATASET.read_text(encoding="utf-8"))
    documents = [(d["doc_id"], d["content"]) for d in data["documents"]]
    queries = data["queries"]

    variants = _build_variants(documents)
    rows = [_evaluate_variant(name, fn, queries) for name, fn in variants.items()]
    by_name = {r["variant"]: r for r in rows}

    bm25_recall = by_name["bm25_only"]["recall@5"]
    hybrid_recall = by_name["hybrid_rrf_rerank"]["recall@5"]
    relative_gain = (
        (hybrid_recall - bm25_recall) / bm25_recall if bm25_recall else 0.0
    )
    passed = relative_gain >= _RELATIVE_GAIN_THRESHOLD

    report = {
        "pillar": "retrieval",
        "timestamp": datetime.now().isoformat(),
        "num_documents": len(documents),
        "num_queries": len(queries),
        "variants": rows,
        "bm25_recall@5": bm25_recall,
        "hybrid_rerank_recall@5": hybrid_recall,
        "relative_recall_gain": relative_gain,
        "threshold_relative_gain": _RELATIVE_GAIN_THRESHOLD,
        "passed": passed,
    }

    _OUT_DIR.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_path = _OUT_DIR / f"retrieval_{ts}.json"
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print("=== Pillar-3 Retrieval Ablation ===")
    print(f"{'variant':<20} {'Recall@5':>9} {'MRR':>7} {'nDCG@10':>9}")
    for r in rows:
        print(
            f"{r['variant']:<20} {r['recall@5']:>9.3f} "
            f"{r['mrr']:>7.3f} {r['ndcg@10']:>9.3f}"
        )
    print(
        f"Relative Recall@5 gain (hybrid+rerank vs bm25): "
        f"{relative_gain * 100:.1f}%  (threshold >= 15%)"
    )
    print(f"PASSED: {passed}")
    print(f"Saved: {out_path}")


if __name__ == "__main__":
    main()
