"""Dependency-free in-memory BM25 retriever.

A compact, pure-Python BM25 implementation used as the lexical baseline and as
one arm of the hybrid retriever. Keeping it dependency-free means the retrieval
ablation runs anywhere (CI, offline) with deterministic scores.
"""

from __future__ import annotations

import math
import re
from collections import Counter

from mini_opencode.services.retrieval.fusion import Candidate

_TOKEN_RE = re.compile(r"[A-Za-z0-9_]+|[\u4e00-\u9fff]+")


def _tokenize(text: str) -> list[str]:
    return _TOKEN_RE.findall((text or "").lower())


class BM25Retriever:
    """Okapi BM25 over an in-memory document corpus."""

    def __init__(
        self,
        documents: list[tuple[str, str]],
        *,
        k1: float = 1.5,
        b: float = 0.75,
        source: str = "bm25",
    ) -> None:
        """Build the BM25 index.

        Args:
            documents: ``(doc_id, content)`` pairs.
            k1: Term-frequency saturation parameter.
            b: Length-normalisation parameter.
            source: Source label applied to returned candidates.
        """
        self.k1 = k1
        self.b = b
        self.source = source
        self.doc_ids = [doc_id for doc_id, _ in documents]
        self.contents = {doc_id: content for doc_id, content in documents}
        self._tokens = {doc_id: _tokenize(content) for doc_id, content in documents}
        self._tf = {doc_id: Counter(toks) for doc_id, toks in self._tokens.items()}
        self._lengths = {doc_id: len(toks) for doc_id, toks in self._tokens.items()}
        self._avg_len = (
            sum(self._lengths.values()) / len(self._lengths) if self._lengths else 0.0
        )
        self._df = self._document_frequencies()
        self._n = len(self.doc_ids)

    def _document_frequencies(self) -> Counter[str]:
        df: Counter[str] = Counter()
        for toks in self._tokens.values():
            for term in set(toks):
                df[term] += 1
        return df

    def _idf(self, term: str) -> float:
        df = self._df.get(term, 0)
        if df == 0:
            return 0.0
        return math.log(1 + (self._n - df + 0.5) / (df + 0.5))

    def score(self, query: str, doc_id: str) -> float:
        """BM25 score of ``doc_id`` for ``query``."""
        tf: Counter[str] = self._tf.get(doc_id, Counter())
        length = self._lengths.get(doc_id, 0)
        score = 0.0
        for term in _tokenize(query):
            if term not in tf:
                continue
            idf = self._idf(term)
            freq = tf[term]
            denom = freq + self.k1 * (
                1 - self.b + self.b * (length / self._avg_len if self._avg_len else 0.0)
            )
            score += idf * (freq * (self.k1 + 1)) / (denom or 1.0)
        return score

    def __call__(self, query: str, k: int) -> list[Candidate]:
        """Return the top-``k`` candidates for ``query`` (best first)."""
        scored = [
            (self.score(query, doc_id), doc_id)
            for doc_id in self.doc_ids
        ]
        scored = [(s, d) for s, d in scored if s > 0.0]
        scored.sort(key=lambda x: x[0], reverse=True)
        return [
            Candidate(
                content=self.contents[doc_id],
                source=self.source,
                score=score,
                doc_id=doc_id,
            )
            for score, doc_id in scored[:k]
        ]
