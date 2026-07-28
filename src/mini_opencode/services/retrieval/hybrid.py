"""HybridRetriever — transform -> multi-retriever recall -> RRF -> rerank.

Orchestrates the full "beyond-RAG" retrieval flow:
    1. (optional) expand the query into variants (keyword / HyDE);
    2. recall candidates from every registered retriever;
    3. fuse the ranked lists with Reciprocal Rank Fusion;
    4. (optional) rerank the fused set for precision.

Retrievers are plain callables ``(query, k) -> list[Candidate]`` so any
source (BM25, vector store, memory provider) can plug in. Every stage is
independently toggleable, which is exactly what the retrieval ablation needs.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Callable

from mini_opencode.services.retrieval.fusion import (
    Candidate,
    reciprocal_rank_fusion,
)
from mini_opencode.services.retrieval.query_transform import QueryTransformer
from mini_opencode.services.retrieval.reranker import Reranker

if TYPE_CHECKING:
    from mini_opencode.agents.profile import RetrievalConfig

# A retriever recalls up to ``k`` candidates for a query.
Retriever = Callable[[str, int], list[Candidate]]


class HybridRetriever:
    """Fuse multiple retrievers with RRF and optional rerank / query rewrite."""

    def __init__(
        self,
        retrievers: dict[str, Retriever],
        *,
        rrf_k: int = 60,
        hybrid: bool = True,
        rerank: bool = True,
        query_transform: bool = False,
        top_k: int = 5,
        transformer: QueryTransformer | None = None,
        reranker: Reranker | None = None,
    ) -> None:
        """Initialise the hybrid retriever.

        Args:
            retrievers: Named retriever callables.
            rrf_k: RRF constant.
            hybrid: Fuse all retrievers (else use the first only).
            rerank: Apply the reranker to the fused set.
            query_transform: Expand the query into variants before recall.
            top_k: Number of candidates to return.
            transformer: Query transformer (built by default if omitted).
            reranker: Reranker (built by default if omitted).
        """
        self.retrievers = retrievers
        self.rrf_k = rrf_k
        self.hybrid = hybrid
        self.rerank = rerank
        self.query_transform = query_transform
        self.top_k = top_k
        self.transformer = transformer or QueryTransformer(enabled=query_transform)
        self.reranker = reranker or Reranker(enabled=rerank)

    @classmethod
    def from_config(
        cls,
        retrievers: dict[str, Retriever],
        config: "RetrievalConfig",
        *,
        transformer: QueryTransformer | None = None,
        reranker: Reranker | None = None,
    ) -> "HybridRetriever":
        """Build a retriever from a profile :class:`RetrievalConfig`."""
        return cls(
            retrievers,
            rrf_k=config.rrf_k,
            hybrid=config.hybrid,
            rerank=config.rerank,
            query_transform=config.query_transform,
            top_k=config.top_k,
            transformer=transformer,
            reranker=reranker,
        )

    def retrieve(self, query: str, k: int | None = None) -> list[Candidate]:
        """Retrieve the best candidates for ``query``.

        Args:
            query: The query string.
            k: Override for the number of candidates to return.

        Returns:
            The ranked candidate list (length <= ``k``).
        """
        top_k = k or self.top_k
        recall_k = max(top_k * 2, top_k)
        queries = (
            self.transformer.transform(query)
            if self.query_transform
            else [query]
        ) or [query]

        per_retriever: list[list[Candidate]] = []
        for retriever in self.retrievers.values():
            per_retriever.append(self._recall(retriever, queries, recall_k))

        if self.hybrid and len(per_retriever) > 1:
            fused = reciprocal_rank_fusion(per_retriever, self.rrf_k)
        elif per_retriever:
            fused = per_retriever[0]
        else:
            fused = []

        if self.rerank and self.reranker:
            return self.reranker.rerank(query, fused, top_k)
        return fused[:top_k]

    @staticmethod
    def _recall(
        retriever: Retriever, queries: list[str], recall_k: int
    ) -> list[Candidate]:
        """Recall across query variants, keeping first occurrence per key."""
        seen: set[str] = set()
        merged: list[Candidate] = []
        for q in queries:
            for cand in retriever(q, recall_k):
                key = cand.doc_id or cand.content.strip()
                if key in seen:
                    continue
                seen.add(key)
                merged.append(cand)
        return merged
