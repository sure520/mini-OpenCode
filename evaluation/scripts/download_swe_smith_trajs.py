#!/usr/bin/env python3
"""下载 SWE-smith Trajectories 数据集并转换为 mini-OpenCode 评测格式。

用法::

    # 下载全部并转换为 reference trajectory 格式
    python evaluation/scripts/download_swe_smith_trajs.py

    # 指定代理（默认 127.0.0.1:7897）
    python evaluation/scripts/download_swe_smith_trajs.py --proxy 127.0.0.1:7897

    # 只下载 N 条（用于快速测试）
    python evaluation/scripts/download_swe_smith_trajs.py --max-rows 100

    # 输出到指定目录
    python evaluation/scripts/download_swe_smith_trajs.py --output evaluation/datasets/swe_smith_trajs.json

前置条件::

    1. 安装 datasets 库: uv pip install datasets
    2. 配置代理（如需要）: 确保代理端口可用
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

# 确保项目根目录在 sys.path 中
_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

import structlog  # noqa: E402

logger = structlog.get_logger(__name__)

# HuggingFace dataset ID
DATASET_ID = "SWE-bench/SWE-smith-trajectories"


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="下载 SWE-smith Trajectories 数据集并转换为评测格式",
    )
    parser.add_argument(
        "--proxy",
        type=str,
        default="127.0.0.1:7897",
        help="HTTP 代理地址 (默认 127.0.0.1:7897)",
    )
    parser.add_argument(
        "--max-rows",
        type=int,
        default=None,
        help="最大下载行数 (默认全部，不含 split 则取前 100 条)",
    )
    parser.add_argument(
        "--output",
        type=str,
        default="evaluation/datasets/swe_smith_trajs.json",
        help="输出文件路径 (默认 evaluation/datasets/swe_smith_trajs.json)",
    )
    parser.add_argument(
        "--format",
        choices=["reference", "raw"],
        default="reference",
        help="输出格式: reference=mini-OpenCode reference_outputs, raw=原始数据",
    )
    parser.add_argument(
        "--only-resolved",
        action="store_true",
        help="仅保留成功解决的轨迹 (resolved=true)",
    )
    parser.add_argument(
        "--no-proxy",
        action="store_true",
        help="不使用代理（直接连接）",
    )
    return parser.parse_args()


def _configure_proxy(proxy: str) -> None:
    """配置 HTTP/HTTPS 代理环境变量。"""
    if not proxy:
        return
    # 确保代理 URL 格式正确
    proxy_url = proxy if proxy.startswith("http") else f"http://{proxy}"
    os.environ["HTTP_PROXY"] = proxy_url
    os.environ["HTTPS_PROXY"] = proxy_url
    os.environ["NO_PROXY"] = "localhost,127.0.0.1,.local"
    print(f"[proxy] HTTP_PROXY={proxy_url}")


def _load_dataset(max_rows: int | None) -> list[dict[str, Any]]:
    """加载 SWE-smith Trajectories 数据集。

    Args:
        max_rows: 最大行数限制

    Returns:
        数据集条目列表
    """
    from datasets import load_dataset

    print(f"[download] Loading dataset: {DATASET_ID}")
    try:
        # 尝试加载默认 split
        ds = load_dataset(DATASET_ID, split="train")
        print(f"[download] Loaded {len(ds)} rows from 'train' split")
    except Exception as e:
        logger.warning("load_dataset.train_failed", error=str(e))
        # 尝试无 split 加载
        ds = load_dataset(DATASET_ID)
        if isinstance(ds, dict):
            split_name = list(ds.keys())[0]
            ds = ds[split_name]
            print(f"[download] Loaded {len(ds)} rows from '{split_name}' split")
        else:
            print(f"[download] Loaded {len(ds)} rows")

    if max_rows is not None:
        n = min(max_rows, len(ds))
        rows = [ds[i] for i in range(n)]
        print(f"[download] Selected first {n} rows")
    else:
        # 默认为前 100 条（避免下载过大数据集）
        default_limit = 100
        rows = [ds[i] for i in range(min(default_limit, len(ds)))]
        print(f"[download] Selected first {min(default_limit, len(ds))} rows (use --max-rows to change)")

    return rows


def _convert_to_reference(
    rows: list[dict[str, Any]],
    only_resolved: bool,
) -> list[dict[str, Any]]:
    """将原始 HF 数据集条目转换为 mini-OpenCode 的 reference_outputs 格式。

    Args:
        rows: 原始数据集行
        only_resolved: 是否仅保留已解决的轨迹

    Returns:
        mini-OpenCode reference_outputs 列表
    """
    from evaluation.adapters.tool_mapper import TrajectoryConverter

    converted: list[dict[str, Any]] = []
    skipped = 0

    for row in rows:
        if only_resolved and not row.get("resolved", False):
            skipped += 1
            continue

        ref_output = TrajectoryConverter.convert_from_hf_dataset(row)
        if ref_output is None:
            skipped += 1
            continue

        converted.append({
            "instance_id": row.get("instance_id", ""),
            "reference_outputs": {
                "tool_trace": ref_output.get("tool_trace", []),
                "messages": ref_output.get("messages", []),
            },
            "resolved": row.get("resolved", False),
        })

    print(f"[convert] Converted {len(converted)} trajectories, skipped {skipped}")
    return converted


def _save_output(
    data: list[dict[str, Any]],
    output_path: str,
    format_type: str,
) -> None:
    """保存转换结果到 JSON 文件。"""
    out_path = Path(output_path)
    if not out_path.is_absolute():
        out_path = Path.cwd() / out_path
    out_path.parent.mkdir(parents=True, exist_ok=True)

    output_data: dict[str, Any] = {
        "dataset_name": "swe_smith_trajs",
        "version": "1.0",
        "source": DATASET_ID,
        "format": format_type,
        "description": (
            "SWE-smith Trajectories 数据集——从 HuggingFace SWE-bench/SWE-smith-trajectories 下载。"
            "每条记录包含 expert SWE-agent 的工具调用轨迹，"
            "已通过 ToolNameMapper 映射为 mini-OpenCode 工具名。"
        ),
        "count": len(data),
        "trajectories": data,
    }

    out_path.write_text(
        json.dumps(output_data, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"[save] Output written to: {out_path}")
    print(f"[save] Total trajectories: {len(data)}")
    print(f"[save] File size: {out_path.stat().st_size / 1024:.1f} KB")


def main() -> None:
    args = _parse_args()

    # 1. 配置代理
    if not args.no_proxy:
        _configure_proxy(args.proxy)
    else:
        print("[proxy] Skipped (--no-proxy)")

    # 2. 下载数据集
    rows = _load_dataset(args.max_rows)

    # 3. 转换格式
    if args.format == "reference":
        converted = _convert_to_reference(rows, args.only_resolved)
    else:
        converted = rows  # raw format

    # 4. 保存
    _save_output(converted, args.output, args.format)

    print("\nDone! 数据集已可用于 trajectory match 评估。")
    print("在 run_eval_langsmith.py 中使用: --trajectory-mode superset")


if __name__ == "__main__":
    main()
