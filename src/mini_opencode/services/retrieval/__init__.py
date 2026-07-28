"""Intelligent retrieval — hybrid BM25+vector fusion, rerank, query rewrite.

Public API:
    - :class:`Candidate`, :func:`reciprocal_rank_fusion` (RRF)
    - :class:`BM25Retriever` (dependency-free lexical baseline)
    - :class:`QueryTransformer` (keyword expansion + optional HyDE)
    - :class:`Reranker`, :func:`lexical_overlap_score`
    - :class:`HybridRetriever` (the full transform -> recall -> RRF -> rerank flow)
"""

from mini_opencode.services.retrieval.bm25 import BM25Retriever
from mini_opencode.services.retrieval.fusion import (
    Candidate,
    reciprocal_rank_fusion,
)
from mini_opencode.services.retrieval.hybrid import HybridRetriever
from mini_opencode.services.retrieval.query_transform import QueryTransformer
from mini_opencode.services.retrieval.reranker import Reranker, lexical_overlap_score

__all__ = [
    "Candidate",
    "reciprocal_rank_fusion",
    "BM25Retriever",
    "QueryTransformer",
    "Reranker",
    "lexical_overlap_score",
    "HybridRetriever",
]
