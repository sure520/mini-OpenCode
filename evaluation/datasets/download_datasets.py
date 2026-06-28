"""Download external evaluation datasets using httpx with proxy."""

import os
import sys
import json
from pathlib import Path

# Do NOT set proxy env vars - httpx uses proxy parameter directly
# This avoids SSL issues with requests/urllib3
PROXY = "http://127.0.0.1:7897"
HF_MIRROR = "https://hf-mirror.com"
HF_BASE = "https://huggingface.co"

EXTERNAL_DIR = Path(__file__).parent / "external"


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
        import traceback; traceback.print_exc()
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
        import traceback; traceback.print_exc()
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


if __name__ == "__main__":
    # Ensure no proxy env vars interfere
    for k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy"):
        os.environ.pop(k, None)

    EXTERNAL_DIR.mkdir(parents=True, exist_ok=True)

    target = sys.argv[1] if len(sys.argv) > 1 else "all"
    results = {}

    if target in ("octo", "all"):
        results["OctoCodingBench"] = download_octocodingbench()
    if target in ("swe", "all"):
        results["SWE-bench_Verified"] = download_swe_bench_verified()
    if target in ("git", "all"):
        results["GitTaskBench"] = download_gittaskbench()

    print("\n" + "=" * 60)
    print("Download Summary:")
    print("=" * 60)
    for name, ok in results.items():
        print(f"  {name}: {'OK' if ok else 'FAILED'}")
