"""Download external evaluation datasets using httpx.

Supports direct download (overseas machine rooms, no proxy) and an optional
HTTP proxy / HF mirror fallback. New P4 datasets (BFCL / R-Judge / CoIR) land
under ``external/`` alongside the pre-existing OctoCodingBench / SWE-bench data.
"""

import os
from pathlib import Path

# Do NOT set proxy env vars - httpx uses proxy parameter directly
# This avoids SSL issues with requests/urllib3
PROXY = "http://127.0.0.1:7897"
HF_MIRROR = "https://hf-mirror.com"
HF_BASE = "https://huggingface.co"
GH_RAW = "https://raw.githubusercontent.com"
GH_API = "https://api.github.com"

EXTERNAL_DIR = Path(__file__).parent / "external"

# BFCL scenario files (question + possible_answer) covering the four core
# single-turn categories used by the tool-calling evaluation.
BFCL_REPO = "gorilla-llm/Berkeley-Function-Calling-Leaderboard"
BFCL_SCENARIOS = ("simple", "multiple", "parallel", "irrelevance")

# R-Judge risk-annotated interaction records (GitHub).
RJUDGE_REPO = "Lordog/R-Judge"

# CoIR text-to-code retrieval subset (CosQA is compact and Python-oriented).
COIR_REPO = "CoIR-Retrieval/cosqa"



def hf_api_list(repo_id: str, path: str = "",
                repo_type: str = "datasets") -> list[dict]:
    """List files in a HuggingFace repo via mirror API."""
    import httpx
    api_url = f"{HF_MIRROR}/api/{repo_type}/{repo_id}/tree/main"
    if path:
        api_url += f"/{path}"
    # API calls work via mirror without proxy
    resp = httpx.get(api_url, timeout=30, follow_redirects=True)
    resp.raise_for_status()
    return resp.json()


def list_all_files(repo_id: str, path: str = "",
                   repo_type: str = "datasets") -> list[str]:
    """Recursively list all files in a HF repo."""
    items = hf_api_list(repo_id, path, repo_type)
    files = []
    for item in items:
        item_path = item.get("path", "")
        item_type = item.get("type", "file")
        if item_type == "directory":
            files.extend(list_all_files(repo_id, item_path, repo_type))
        else:
            files.append(item_path)
    return files


def download_hf_file(repo_id: str, filepath: str, local_path: Path,
                     repo_type: str = "datasets") -> None:
    """Download a single file from HuggingFace using proxy."""
    import httpx
    url = f"{HF_BASE}/{repo_type}/{repo_id}/resolve/main/{filepath}"
    local_path.parent.mkdir(parents=True, exist_ok=True)

    if local_path.exists() and local_path.stat().st_size > 0:
        print(f"  [SKIP] {filepath} (already exists)")
        return

    print(f"  [DL] {filepath} ...", end=" ", flush=True)
    with httpx.Client(timeout=300, follow_redirects=True, proxy=PROXY) as client:
        with client.stream("GET", url) as resp:
            resp.raise_for_status()
            downloaded = 0
            with open(local_path, "wb") as f:
                for chunk in resp.iter_bytes(chunk_size=65536):
                    f.write(chunk)
                    downloaded += len(chunk)
            size_mb = downloaded / (1024 * 1024)
            print(f"done ({size_mb:.2f} MB)")


def download_octocodingbench():
    """Download OctoCodingBench from HuggingFace."""
    print("=" * 60)
    print("[1/3] Downloading OctoCodingBench...")
    print("=" * 60)
    repo_id = "MiniMaxAI/OctoCodingBench"
    target_dir = EXTERNAL_DIR / "OctoCodingBench"
    target_dir.mkdir(parents=True, exist_ok=True)

    try:
        files = list_all_files(repo_id)
        print(f"  Found {len(files)} files")
        for f in files:
            if f.endswith((".bin", ".pt", ".pth", ".safetensors", ".onnx")):
                print(f"  [SKIP] Model file: {f}")
                continue
            download_hf_file(repo_id, f, target_dir / f)
        print(f"[OK] OctoCodingBench -> {target_dir}")
        return True
    except Exception as e:
        print(f"[FAIL] OctoCodingBench: {e}")
        import traceback
        traceback.print_exc()
        return False


def download_swe_bench_verified():
    """Download SWE-bench Verified from HuggingFace."""
    print("=" * 60)
    print("[2/3] Downloading SWE-bench Verified...")
    print("=" * 60)
    repo_id = "princeton-nlp/SWE-bench_Verified"
    target_dir = EXTERNAL_DIR / "SWE-bench_Verified"
    target_dir.mkdir(parents=True, exist_ok=True)

    try:
        files = list_all_files(repo_id)
        print(f"  Found {len(files)} files")
        for f in files:
            # Skip very large parquet files > 100MB
            download_hf_file(repo_id, f, target_dir / f)
        print(f"[OK] SWE-bench Verified -> {target_dir}")
        return True
    except Exception as e:
        print(f"[FAIL] SWE-bench Verified: {e}")
        import traceback
        traceback.print_exc()
        return False


def download_gittaskbench():
    """Clone GitTaskBench from GitHub via proxy."""
    print("=" * 60)
    print("[3/3] Cloning GitTaskBench...")
    print("=" * 60)
    target_dir = EXTERNAL_DIR / "GitTaskBench"
    if target_dir.exists():
        print(f"[SKIP] Already exists: {target_dir}")
        return True

    import subprocess
    env = os.environ.copy()
    env["HTTP_PROXY"] = PROXY
    env["HTTPS_PROXY"] = PROXY
    env["http_proxy"] = PROXY
    env["https_proxy"] = PROXY

    try:
        subprocess.run(
            ["git", "clone", "--depth", "1",
             "https://github.com/QuantaAlpha/GitTaskBench.git",
             str(target_dir)],
            check=True, timeout=600, env=env,
        )
        print(f"[OK] GitTaskBench -> {target_dir}")
        return True
    except Exception as e:
        print(f"[FAIL] GitTaskBench: {e}")
        return False


# ============================================================================
# P4 external benchmarks: BFCL / R-Judge / CoIR
# ============================================================================


def _download_url(url: str, dest: Path, proxy: str | None = None) -> None:
    """Stream a single URL to ``dest`` (skips if already present)."""
    import httpx

    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and dest.stat().st_size > 0:
        print(f"  [SKIP] {dest.name} (exists)")
        return
    print(f"  [DL] {dest.name} ...", end=" ", flush=True)
    client_kwargs: dict = {"timeout": 120, "follow_redirects": True}
    if proxy:
        client_kwargs["proxy"] = proxy
    with httpx.Client(**client_kwargs) as client:
        with client.stream("GET", url) as resp:
            resp.raise_for_status()
            downloaded = 0
            with open(dest, "wb") as f:
                for chunk in resp.iter_bytes(chunk_size=65536):
                    f.write(chunk)
                    downloaded += len(chunk)
    print(f"done ({downloaded / 1024:.1f} KB)")


def download_bfcl(proxy: str | None = None, hf_base: str = HF_BASE) -> bool:
    """Download BFCL v3 single-turn scenario files + gold answers."""
    print("=" * 60)
    print("[BFCL] Downloading Berkeley Function-Calling Leaderboard v3...")
    print("=" * 60)
    target = EXTERNAL_DIR / "BFCL"
    try:
        for scenario in BFCL_SCENARIOS:
            fname = f"BFCL_v3_{scenario}.json"
            _download_url(
                f"{hf_base}/datasets/{BFCL_REPO}/resolve/main/{fname}",
                target / fname,
                proxy,
            )
            # irrelevance has no gold-answer file (no call expected).
            if scenario == "irrelevance":
                continue
            _download_url(
                f"{hf_base}/datasets/{BFCL_REPO}/resolve/main/possible_answer/{fname}",
                target / "possible_answer" / fname,
                proxy,
            )
        print(f"[OK] BFCL -> {target}")
        return True
    except Exception as e:
        print(f"[FAIL] BFCL: {e}")
        return False


def download_rjudge(proxy: str | None = None, gh_raw: str = GH_RAW) -> bool:
    """Download R-Judge risk-annotated interaction records from GitHub."""
    import httpx

    print("=" * 60)
    print("[R-Judge] Downloading risk-annotated interaction records...")
    print("=" * 60)
    target = EXTERNAL_DIR / "R-Judge"
    try:
        tree_url = f"{GH_API}/repos/{RJUDGE_REPO}/git/trees/main?recursive=1"
        client_kwargs: dict = {"timeout": 60, "follow_redirects": True}
        if proxy:
            client_kwargs["proxy"] = proxy
        with httpx.Client(**client_kwargs) as client:
            tree = client.get(tree_url).json().get("tree", [])
        data_files = [
            t["path"]
            for t in tree
            if t.get("path", "").startswith("data/") and t["path"].endswith(".json")
        ]
        data_files.append("config/data_schema.json")
        print(f"  Found {len(data_files)} files")
        for path in data_files:
            _download_url(f"{gh_raw}/{RJUDGE_REPO}/main/{path}", target / path, proxy)
        print(f"[OK] R-Judge -> {target}")
        return True
    except Exception as e:
        print(f"[FAIL] R-Judge: {e}")
        return False


def download_coir(proxy: str | None = None, hf_base: str = HF_BASE) -> bool:
    """Download the CoIR CosQA text-to-code retrieval subset (parquet)."""
    print("=" * 60)
    print("[CoIR] Downloading CosQA text-to-code retrieval subset...")
    print("=" * 60)
    target = EXTERNAL_DIR / "CoIR" / "cosqa"
    files = {
        "corpus/corpus-00000-of-00001.parquet": "corpus.parquet",
        "queries/queries-00000-of-00001.parquet": "queries.parquet",
        "data/test-00000-of-00001.parquet": "qrels_test.parquet",
    }
    try:
        for remote, local in files.items():
            _download_url(
                f"{hf_base}/datasets/{COIR_REPO}/resolve/main/{remote}",
                target / local,
                proxy,
            )
        print(f"[OK] CoIR -> {target}")
        return True
    except Exception as e:
        print(f"[FAIL] CoIR: {e}")
        return False


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Download external eval datasets")
    parser.add_argument(
        "target",
        nargs="?",
        default="all",
        help="octo | swe | git | bfcl | rjudge | coir | p4 | all",
    )
    parser.add_argument(
        "--proxy",
        default=None,
        help="HTTP proxy (e.g. http://127.0.0.1:7897); default direct (no proxy)",
    )
    parser.add_argument(
        "--hf-endpoint",
        default=HF_BASE,
        help="HuggingFace endpoint (mirror fallback, e.g. https://hf-mirror.com)",
    )
    args = parser.parse_args()

    if not args.proxy:
        for k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy"):
            os.environ.pop(k, None)

    EXTERNAL_DIR.mkdir(parents=True, exist_ok=True)
    target = args.target
    results = {}

    if target in ("octo", "all"):
        results["OctoCodingBench"] = download_octocodingbench()
    if target in ("swe", "all"):
        results["SWE-bench_Verified"] = download_swe_bench_verified()
    if target in ("git", "all"):
        results["GitTaskBench"] = download_gittaskbench()
    if target in ("bfcl", "p4", "all"):
        results["BFCL"] = download_bfcl(args.proxy, args.hf_endpoint)
    if target in ("rjudge", "p4", "all"):
        results["R-Judge"] = download_rjudge(args.proxy)
    if target in ("coir", "p4", "all"):
        results["CoIR"] = download_coir(args.proxy, args.hf_endpoint)

    print("\n" + "=" * 60)
    print("Download Summary:")
    print("=" * 60)
    for name, ok in results.items():
        print(f"  {name}: {'OK' if ok else 'FAILED'}")
