"""L1 offline unit tests for retrieval corpus construction (plan step 4-4)."""

from __future__ import annotations

from pathlib import Path

import pytest

from evaluation.scripts.build_retrieval_corpus import (
    build_coir_corpus,
    build_repo_corpus,
    chunk_source,
)

_COIR_DIR = Path("evaluation/datasets/external/CoIR/cosqa")


class TestChunkSource:
    def test_produces_chunks(self):
        docs = chunk_source(max_docs=200)
        assert len(docs) == 200
        for d in docs:
            assert d["doc_id"] and d["content"]
            assert d["kind"] in {"function", "class"}
            assert d["file"].endswith(".py")

    def test_doc_ids_unique(self):
        docs = chunk_source(max_docs=500)
        ids = [d["doc_id"] for d in docs]
        assert len(ids) == len(set(ids))

    def test_content_is_source_segment(self):
        docs = chunk_source(max_docs=50)
        for d in docs:
            head = d["content"].lstrip()
            assert head.startswith(("def ", "async def ", "class ", "@"))


class TestRepoCorpus:
    def test_build_and_gold_alignment(self):
        data = build_repo_corpus(max_docs=300)
        assert data["num_documents"] == 300
        assert data["queries"]
        doc_ids = {d["doc_id"] for d in data["documents"]}
        for q in data["queries"]:
            assert q["gold_ids"]
            # Every gold id must exist in the corpus (alignment).
            assert all(g in doc_ids for g in q["gold_ids"])
            assert q["query_type"] in {"commit", "docstring", "abbrev", "typo"}

    def test_query_dedup(self):
        data = build_repo_corpus(max_docs=400)
        texts = [q["query"].lower() for q in data["queries"]]
        assert len(texts) == len(set(texts))

    def test_hard_variants_present_when_docstrings_exist(self):
        data = build_repo_corpus(max_docs=600)
        types = {q["query_type"] for q in data["queries"]}
        assert "docstring" in types


class TestCoirCorpus:
    def _available(self) -> bool:
        return (_COIR_DIR / "corpus.parquet").exists()

    def test_build_respects_doc_budget(self):
        if not self._available():
            pytest.skip("CoIR data not downloaded")
        data = build_coir_corpus(max_docs=100)
        assert data["num_documents"] <= 100
        assert data["num_queries"] <= 100

    def test_gold_ids_within_corpus(self):
        if not self._available():
            pytest.skip("CoIR data not downloaded")
        data = build_coir_corpus(max_docs=120)
        doc_ids = {d["doc_id"] for d in data["documents"]}
        for q in data["queries"]:
            assert q["gold_ids"]
            assert all(g in doc_ids for g in q["gold_ids"])

    def test_query_type_labelled(self):
        if not self._available():
            pytest.skip("CoIR data not downloaded")
        data = build_coir_corpus(max_docs=80)
        assert all(q["query_type"] == "cosqa" for q in data["queries"])
