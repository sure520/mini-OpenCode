"""Query transformation — keyword expansion + optional HyDE rewriting.

Query-side transformation widens recall before retrieval:
    - keyword expansion: a cheap, deterministic distillation of the query to
      its salient terms (helps lexical/BM25 recall);
    - HyDE (Hypothetical Document Embeddings): an optional LLM step that drafts
      a hypothetical answer whose embedding often retrieves better than the
      bare question.

Both are opt-in. With transformation disabled the transformer returns just the
original query, so the hot path stays free and deterministic.
"""

from __future__ import annotations

import re
from typing import Any

# Minimal English/Chinese stopword set for keyword extraction.
_STOPWORDS = {
    "the", "a", "an", "of", "to", "in", "on", "for", "and", "or", "is", "are",
    "how", "what", "why", "do", "does", "i", "you", "it", "this", "that",
    "please", "help", "me", "with", "my", "can", "will",
    "的", "了", "吗", "呢", "怎么", "如何", "请", "帮", "我", "一下", "这个",
}
_TOKEN_RE = re.compile(r"[A-Za-z0-9_]+|[\u4e00-\u9fff]+")


class QueryTransformer:
    """Produce query variants (original + keyword expansion + optional HyDE)."""

    def __init__(
        self,
        *,
        enabled: bool = False,
        hyde_model: Any | None = None,
    ) -> None:
        """Initialise the transformer.

        Args:
            enabled: When ``False``, :meth:`transform` returns ``[query]``.
            hyde_model: Optional chat model exposing ``.invoke(prompt)`` used to
                draft a hypothetical document. ``None`` disables HyDE.
        """
        self.enabled = enabled
        self.hyde_model = hyde_model

    def transform(self, query: str) -> list[str]:
        """Return de-duplicated query variants (original first).

        Args:
            query: The raw user/query string.

        Returns:
            A list of query variants; ``[query]`` when disabled/empty.
        """
        base = (query or "").strip()
        if not base or not self.enabled:
            return [base] if base else []

        variants = [base]
        keywords = self._keywords(base)
        if keywords and keywords != base:
            variants.append(keywords)
        hyde = self._hyde(base)
        if hyde:
            variants.append(hyde)
        return list(dict.fromkeys(variants))

    def _keywords(self, query: str) -> str:
        """Extract salient terms (stopwords removed), preserving order."""
        tokens = _TOKEN_RE.findall(query.lower())
        kept = [t for t in tokens if t not in _STOPWORDS and len(t) > 1]
        return " ".join(dict.fromkeys(kept))

    def _hyde(self, query: str) -> str:
        """Draft a hypothetical document via the model, or ``""`` on failure."""
        if self.hyde_model is None:
            return ""
        try:
            prompt = (
                "Write a short, factual paragraph that would directly answer "
                f"the following question. Answer only.\n\nQuestion: {query}"
            )
            resp = self.hyde_model.invoke(prompt)
            text = getattr(resp, "content", resp)
            return str(text).strip()
        except Exception:
            return ""
