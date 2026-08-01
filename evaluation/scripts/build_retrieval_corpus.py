#!/usr/bin/env python3
"""Build retrieval corpora for the hybrid-retrieval evaluation (plan step 4-2).

Provides two real corpora that replace the saturated 16-document legacy set:

* **repo**  — the project's own ``src/mini_opencode`` source, AST-chunked by
  function/class (1500+ chunks). Queries come from git-log change descriptions
  (commits touching ≤3 files → gold = chunks in those files) augmented with
  docstring-derived queries; hard variants (abbreviation/typo) are injected to
  resist vector saturation.
* **coir**  — the downloaded CoIR CosQA text-to-code subset (parquet), mapped to
  ``{documents, queries}`` via its test qrels.

Both builders emit the shape the retrieval evaluation consumes::

    {"documents": [{"doc_id", "content", ...}],
     "queries":   [{"query", "gold_ids", "query_type"}]}

Usage::

    python -m evaluation.scripts.build_retrieval_corpus --corpus repo --max-docs 1000
    python -m evaluation.scripts.build_retrieval_corpus --corpus coir --max-docs 1000
"""

from __future__ import annotations

import argparse
import ast
import json
import re
import subprocess
from pathlib import Path
from typing import Any

_SRC_ROOT = Path("src/mini_opencode")
_COIR_DIR = Path("evaluation/datasets/external/CoIR/cosqa")
_OUT_DIR = Path("evaluation/datasets/pillars")


# --- Repo corpus (AST chunking) -------------------------------------------


def chunk_source(root: Path = _SRC_ROOT, max_docs: int | None = None) -> list[dict[str, Any]]:
    """AST-chunk Python source into function/class documents.

    Args:
        root: Source root to walk.
        max_docs: Optional cap on the number of chunks.

    Returns:
        A list of ``{doc_id, content, file, symbol, kind}`` dicts.
    """
    docs: list[dict[str, Any]] = []
    for path in sorted(root.rglob("*.py")):
        rel = path.as_posix()
        try:
            source = path.read_text(encoding="utf-8")
            tree = ast.parse(source)
        except (SyntaxError, UnicodeDecodeError):
            continue
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                segment = ast.get_source_segment(source, node)
                if not segment:
                    continue
                kind = "class" if isinstance(node, ast.ClassDef) else "function"
                docs.append({
                    "doc_id": f"{rel}::{node.name}@{node.lineno}",
                    "content": segment,
                    "file": rel,
                    "symbol": node.name,
                    "kind": kind,
                })
                if max_docs is not None and len(docs) >= max_docs:
                    return docs
    return docs


def _first_docstring_sentence(content: str) -> str | None:
    """Extract the first docstring sentence from a chunk, if any."""
    try:
        node = ast.parse(content).body[0]
    except (SyntaxError, IndexError):
        return None
    doc = ast.get_docstring(node) if isinstance(
        node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
    ) else None
    if not doc:
        return None
    first = re.split(r"(?<=[.!?])\s|\n", doc.strip())[0].strip()
    return first if len(first) > 12 else None


def _git_log_queries(root: Path, corpus_files: set[str]) -> list[dict[str, Any]]:
    """Derive queries from git commits touching ≤3 files within the corpus."""
    try:
        raw = subprocess.run(
            ["git", "log", "--no-merges", "--pretty=format:__C__%s", "--name-only", "--", str(root)],
            capture_output=True, text=True, timeout=60, check=True,
        ).stdout
    except (subprocess.SubprocessError, FileNotFoundError):
        return []

    queries: list[dict[str, Any]] = []
    subject = ""
    files: list[str] = []

    def flush() -> None:
        py = [f for f in files if f.endswith(".py") and f in corpus_files]
        if subject and 1 <= len(py) <= 3:
            queries.append({"query": subject, "gold_files": py, "query_type": "commit"})

    for line in raw.splitlines():
        if line.startswith("__C__"):
            flush()
            subject = line[len("__C__"):].strip()
            files = []
        elif line.strip():
            files.append(line.strip())
    flush()
    return queries


def _make_hard_variant(query: str) -> tuple[str, str] | None:
    """Produce an abbreviation or typo variant of a query (harder retrieval)."""
    words = query.split()
    if len(words) >= 4:
        abbrev = " ".join(w for i, w in enumerate(words) if i % 2 == 0)
        return abbrev, "abbrev"
    if len(query) > 10:
        idx = len(query) // 2
        typo = query[:idx] + query[idx + 1] + query[idx] + query[idx + 2:]
        return typo, "typo"
    return None


def build_repo_corpus(max_docs: int | None, hard_ratio: float = 0.2) -> dict[str, Any]:
    """Build the repo corpus with git-log + docstring queries and hard variants."""
    docs = chunk_source(_SRC_ROOT, max_docs)
    corpus_files = {d["file"] for d in docs}
    by_file: dict[str, list[str]] = {}
    for d in docs:
        by_file.setdefault(d["file"], []).append(d["doc_id"])

    queries: list[dict[str, Any]] = []
    seen: set[str] = set()

    for q in _git_log_queries(_SRC_ROOT, corpus_files):
        gold = [doc_id for f in q["gold_files"] for doc_id in by_file.get(f, [])]
        if gold and q["query"].lower() not in seen:
            seen.add(q["query"].lower())
            queries.append({"query": q["query"], "gold_ids": gold, "query_type": "commit"})

    # Augment with docstring-derived queries (gold = the documenting chunk).
    for d in docs:
        sentence = _first_docstring_sentence(d["content"])
        if sentence and sentence.lower() not in seen:
            seen.add(sentence.lower())
            queries.append({"query": sentence, "gold_ids": [d["doc_id"]], "query_type": "docstring"})

    # Inject hard variants (abbreviation/typo) of a fraction of docstring queries.
    docstring_qs = [q for q in queries if q["query_type"] == "docstring"]
    hard_target = int(len(docstring_qs) * hard_ratio)
    hard: list[dict[str, Any]] = []
    for q in docstring_qs:
        if len(hard) >= hard_target:
            break
        variant = _make_hard_variant(q["query"])
        if variant and variant[0].lower() not in seen:
            seen.add(variant[0].lower())
            hard.append({"query": variant[0], "gold_ids": q["gold_ids"], "query_type": variant[1]})
    queries.extend(hard)

    return {
        "corpus": "repo",
        "description": "mini-OpenCode source AST chunks; queries from git log + docstrings + hard variants.",
        "num_documents": len(docs),
        "num_queries": len(queries),
        "documents": docs,
        "queries": queries,
    }


# --- CoIR corpus (parquet) ------------------------------------------------


def build_coir_corpus(max_docs: int | None, max_queries: int = 200) -> dict[str, Any]:
    """Build the CoIR CosQA subset from downloaded parquet files."""
    import pyarrow.parquet as pq

    corpus_tbl = pq.read_table(_COIR_DIR / "corpus.parquet").to_pylist()
    query_tbl = pq.read_table(_COIR_DIR / "queries.parquet").to_pylist()
    qrels = pq.read_table(_COIR_DIR / "qrels_test.parquet").to_pylist()

    corpus_by_id = {r["_id"]: r["text"] for r in corpus_tbl}
    query_by_id = {r["_id"]: r["text"] for r in query_tbl}

    # When a doc budget is given, keep the query count within it so the gold
    # docs alone do not blow past ``max_docs`` (each CosQA query ~1 gold doc).
    if max_docs is not None:
        max_queries = min(max_queries, max_docs)

    # Gather gold pairs, then a document subset covering the gold + filler.
    gold_map: dict[str, list[str]] = {}
    for rel in qrels:
        if str(rel.get("score", "0")) != "0":
            gold_map.setdefault(rel["query-id"], []).append(rel["corpus-id"])

    needed_docs: list[str] = []
    seen_docs: set[str] = set()
    queries: list[dict[str, Any]] = []
    for qid, gold_ids in gold_map.items():
        if qid not in query_by_id:
            continue
        for cid in gold_ids:
            if cid in corpus_by_id and cid not in seen_docs:
                seen_docs.add(cid)
                needed_docs.append(cid)
        queries.append({"query": query_by_id[qid], "gold_ids": gold_ids, "query_type": "cosqa"})
        if len(queries) >= max_queries:
            break

    # Fill up to max_docs with additional corpus documents.
    for cid, _text in corpus_by_id.items():
        if max_docs is not None and len(needed_docs) >= max_docs:
            break
        if cid not in seen_docs:
            seen_docs.add(cid)
            needed_docs.append(cid)

    documents = [{"doc_id": cid, "content": corpus_by_id[cid]} for cid in needed_docs]
    # Keep only gold ids that survived the doc subset.
    doc_id_set = {d["doc_id"] for d in documents}
    for q in queries:
        q["gold_ids"] = [g for g in q["gold_ids"] if g in doc_id_set]
    queries = [q for q in queries if q["gold_ids"]]

    return {
        "corpus": "coir",
        "description": "CoIR CosQA text-to-code subset (test qrels).",
        "num_documents": len(documents),
        "num_queries": len(queries),
        "documents": documents,
        "queries": queries,
    }


def build(corpus: str, max_docs: int | None) -> dict[str, Any]:
    """Dispatch to the requested corpus builder."""
    if corpus == "repo":
        return build_repo_corpus(max_docs)
    if corpus == "coir":
        return build_coir_corpus(max_docs)
    raise ValueError(f"unknown corpus: {corpus}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Build retrieval corpus")
    parser.add_argument("--corpus", choices=["repo", "coir"], default="repo")
    parser.add_argument("--max-docs", type=int, default=1000)
    parser.add_argument("--out", default=None)
    args = parser.parse_args()

    data = build(args.corpus, args.max_docs)
    out = Path(args.out) if args.out else _OUT_DIR / f"retrieval_corpus_{args.corpus}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        f"[retrieval-corpus] {args.corpus}: {data['num_documents']} docs, "
        f"{data['num_queries']} queries -> {out}"
    )


if __name__ == "__main__":
    main()
