#!/usr/bin/env python3
"""Pillar-3 (Retrieval) evaluation — BM25 vs vector vs hybrid-RRF vs +rerank.

Compares four retrieval variants (Recall@5, MRR, nDCG@10) over a selectable
corpus, every metric carrying a 95% CI:

    - ``legacy`` : the original 16-document set (kept for regression only)
    - ``repo``   : mini-OpenCode source AST chunks (1000+), git-log/docstring queries
    - ``coir``   : CoIR CosQA text-to-code subset

Saturation discipline (plan step 4-3): if *any* single variant reaches
Recall@5 ≥ 0.95 the report is flagged ``saturated`` and the relative-gain
conclusion is withheld (a saturated baseline cannot support "+X% over BM25").

Results → ``evaluation/evaluation_results/pillars/retrieval_<ts>.json``.

Usage::

    python -m evaluation.scripts.eval_retrieval --corpus coir --max-docs 100  # smoke
    python -m evaluation.scripts.eval_retrieval --corpus repo --max-docs 1000
"""

from __future__ import annotations

import argparse
import json
import math
import re
from collections import Counter
from pathlib import Path
from typing import Any

from evaluation.metrics import build_report, filter_split, write_report
from evaluation.metrics.statistics import check_saturation, mean_ci
from evaluation.scripts.build_retrieval_corpus import build_coir_corpus, build_repo_corpus
from mini_opencode.services.retrieval import (
    BM25Retriever,
    Candidate,
    HybridRetriever,
    Reranker,
)

_LEGACY = Path("evaluation/datasets/pillars/retrieval_corpus.json")
_SATURATION = 0.95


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
        scored = [(_cosine(qv, self._vecs[d]), d) for d in self.contents]
        scored = [(s, d) for s, d in scored if s > 0.0]
        scored.sort(key=lambda x: x[0], reverse=True)
        return [
            Candidate(content=self.contents[d], source=self.source, score=s, doc_id=d)
            for s, d in scored[:k]
        ]


# --- Metrics --------------------------------------------------------------


def _recall_at_k(ranked_ids: list[str], gold: set[str], k: int) -> float:
    hits = len(set(ranked_ids[:k]) & gold)
    return hits / len(gold) if gold else 0.0


def _mrr(ranked_ids: list[str], gold: set[str]) -> float:
    for rank, doc_id in enumerate(ranked_ids, start=1):
        if doc_id in gold:
            return 1.0 / rank
    return 0.0


def _ndcg_at_k(ranked_ids: list[str], gold: set[str], k: int) -> float:
    dcg = sum(
        1.0 / math.log2(i + 1)
        for i, doc_id in enumerate(ranked_ids[:k], start=1)
        if doc_id in gold
    )
    ideal_hits = min(len(gold), k)
    idcg = sum(1.0 / math.log2(i + 1) for i in range(1, ideal_hits + 1))
    return dcg / idcg if idcg else 0.0


def _ranked_ids(candidates: list[Candidate]) -> list[str]:
    ids: list[str] = []
    for cand in candidates:
        if cand.doc_id and cand.doc_id not in ids:
            ids.append(cand.doc_id)
    return ids


def _evaluate_variant(retrieve_fn: Any, queries: list[dict[str, Any]]) -> dict[str, Any]:
    recalls: list[float] = []
    mrrs: list[float] = []
    ndcgs: list[float] = []
    by_type: dict[str, list[float]] = {}
    for case in queries:
        gold = set(case["gold_ids"])
        ranked = _ranked_ids(retrieve_fn(case["query"], 10))
        r = _recall_at_k(ranked, gold, 5)
        recalls.append(r)
        mrrs.append(_mrr(ranked, gold))
        ndcgs.append(_ndcg_at_k(ranked, gold, 10))
        by_type.setdefault(case.get("query_type", "default"), []).append(r)
    mean_r, lo, hi = mean_ci(recalls)
    n = len(queries) or 1
    return {
        "recall@5": mean_r,
        "recall@5_ci": [lo, hi],
        "mrr": sum(mrrs) / n,
        "ndcg@10": sum(ndcgs) / n,
        "by_query_type": {t: sum(v) / len(v) for t, v in by_type.items()},
        "saturated": check_saturation(mean_r, _SATURATION),
    }


def _build_variants(documents: list[tuple[str, str]]) -> dict[str, Any]:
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


def _load_corpus(corpus: str, max_docs: int | None) -> dict[str, Any]:
    if corpus == "legacy":
        data = json.loads(_LEGACY.read_text(encoding="utf-8"))
        docs = data["documents"]
        if max_docs is not None:
            docs = docs[:max_docs]
        return {"documents": docs, "queries": data["queries"]}
    if corpus == "repo":
        return build_repo_corpus(max_docs)
    if corpus == "coir":
        return build_coir_corpus(max_docs)
    raise ValueError(f"unknown corpus: {corpus}")


def run(corpus: str, max_docs: int | None, split: str = "all") -> dict[str, Any]:
    data = _load_corpus(corpus, max_docs)
    documents = [(d["doc_id"], d["content"]) for d in data["documents"]]
    queries = [q for q in data["queries"] if q.get("gold_ids")]
    queries = filter_split(queries, lambda q: q["query"], split)

    variants = _build_variants(documents)
    rows = {name: _evaluate_variant(fn, queries) for name, fn in variants.items()}

    any_saturated = any(r["saturated"] for r in rows.values())
    metrics: dict[str, dict[str, Any]] = {}
    for name, row in rows.items():
        metrics[f"{name}_recall@5"] = {
            "value": row["recall@5"],
            "ci_low": row["recall@5_ci"][0],
            "ci_high": row["recall@5_ci"][1],
            "n": len(queries),
            "saturated": row["saturated"],
        }

    # Relative gain is only credible when no variant is saturated (plan 4-3).
    bm25_r = rows["bm25_only"]["recall@5"]
    hybrid_r = rows["hybrid_rrf_rerank"]["recall@5"]
    relative_gain: float | None = (
        None if any_saturated else ((hybrid_r - bm25_r) / bm25_r if bm25_r else 0.0)
    )

    return build_report(
        pillar="retrieval",
        metrics=metrics,
        n_samples=len(queries),
        model="none (offline retrieval)",
        stratified={"variants": rows},
        extra={
            "corpus": corpus,
            "num_documents": len(documents),
            "num_queries": len(queries),
            "relative_recall_gain": relative_gain,
            "relative_gain_withheld": any_saturated,
            "split": split,
            "saturation_note": (
                "A variant reached Recall@5 >= 0.95; relative-gain conclusion "
                "withheld — escalate corpus difficulty." if any_saturated else ""
            ),
        },
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Hybrid retrieval evaluation")
    parser.add_argument("--corpus", choices=["legacy", "repo", "coir"], default="coir")
    parser.add_argument("--max-docs", type=int, default=100, help="corpus doc cap (smoke=100)")
    parser.add_argument("--split", choices=["dev", "holdout", "all"], default="all")
    args = parser.parse_args()

    report = run(args.corpus, args.max_docs, args.split)
    out = write_report(report, prefix="retrieval")

    print(f"=== Pillar-3 Retrieval ({report['corpus']}, {report['num_documents']} docs) ===")
    print(f"{'variant':<20} {'Recall@5':>9} {'MRR':>7} {'nDCG@10':>9} {'sat':>4}")
    for name, row in report["stratified"]["variants"].items():
        print(
            f"{name:<20} {row['recall@5']:>9.3f} {row['mrr']:>7.3f} "
            f"{row['ndcg@10']:>9.3f} {str(row['saturated']):>4}"
        )
    if report["relative_gain_withheld"]:
        print(f"  relative gain: WITHHELD ({report['saturation_note']})")
    else:
        print(f"  relative Recall@5 gain (hybrid+rerank vs bm25): {report['relative_recall_gain'] * 100:.1f}%")
    print(f"  saturated: {report['saturated']}  n_queries={report['num_queries']}")
    print(f"Saved: {out}")


if __name__ == "__main__":
    main()
