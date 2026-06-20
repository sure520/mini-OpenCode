"""下载并转换标准 Coding Agent 评测基准数据集。

支持的数据集:
- HumanEval (OpenAI): 164 题 Python 函数补全，含单元测试
- MBPP (Google Research): 974 题基础 Python 编程，含 assert 测试

用法:
    python evaluation/scripts/download_benchmarks.py                    # 各取 30 题
    python evaluation/scripts/download_benchmarks.py --count 50         # 各取 50 题
    python evaluation/scripts/download_benchmarks.py --count 20 --seed 42
    python evaluation/scripts/download_benchmarks.py --dataset humaneval # 只下载 HumanEval
"""

from __future__ import annotations

import argparse
import gzip
import json
import random
import re
import sys
import urllib.request
from pathlib import Path
from typing import Any

# 数据源 URL
HUMANEVAL_URL = (
    "https://raw.githubusercontent.com/openai/human-eval/master/data/HumanEval.jsonl.gz"
)
MBPP_URL = (
    "https://raw.githubusercontent.com/google-research/google-research/"
    "master/mbpp/mbpp.jsonl"
)

# 输出目录
OUTPUT_DIR = Path(__file__).resolve().parent.parent / "datasets"

# 标准 rubric 模板（适用于代码生成评测）
STANDARD_RUBRIC = [
    {
        "name": "correctness",
        "description": "Solution passes all provided test cases",
        "weight": 0.5,
        "scale": 5,
    },
    {
        "name": "completeness",
        "description": "Edge cases and boundary conditions are handled",
        "weight": 0.3,
        "scale": 5,
    },
    {
        "name": "readability",
        "description": "Code is clean, well-structured, and follows conventions",
        "weight": 0.2,
        "scale": 5,
    },
]


def download_text(url: str, timeout: int = 60) -> str:
    """下载 URL 内容并返回文本。

    Args:
        url: 要下载的 URL
        timeout: 超时秒数

    Returns:
        下载的文本内容

    Raises:
        RuntimeError: 下载失败
    """
    try:
        req = urllib.request.Request(
            url, headers={"User-Agent": "mini-OpenCode-eval/1.0"}
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = resp.read()
            # HumanEval 是 gzip 压缩的
            if url.endswith(".gz"):
                data = gzip.decompress(data)
            return data.decode("utf-8")
    except Exception as e:
        raise RuntimeError(f"Failed to download {url}: {e}") from e


def parse_jsonl(text: str) -> list[dict[str, Any]]:
    """解析 JSONL 格式文本（每行一个 JSON 对象）。

    Args:
        text: JSONL 格式文本

    Returns:
        解析后的字典列表
    """
    results: list[dict[str, Any]] = []
    for line in text.strip().splitlines():
        line = line.strip()
        if line:
            results.append(json.loads(line))
    return results


# ==================== HumanEval 转换 ====================


def convert_humaneval_task(item: dict[str, Any]) -> dict[str, Any]:
    """将 HumanEval 原始数据转换为 TaskDefinition 格式。

    HumanEval 格式:
        task_id: "test/0"
        prompt: 函数签名 + docstring
        canonical_solution: 参考解答
        test: "def check(candidate):\\n    assert ..."
        entry_point: 函数名

    转换策略:
    - Agent 需要创建 {entry_point}.py 文件，完成函数实现
    - 预置 test_{entry_point}.py 测试文件（导入函数并运行 check）
    - test_pass 规则校验测试是否通过
    """
    task_id: str = item["task_id"]
    entry_point: str = item["entry_point"]
    prompt_code: str = item["prompt"]
    test_code: str = item["test"]
    canonical_solution: str = item.get("canonical_solution", "")

    # 生成安全的名称
    safe_name = task_id.replace("/", "_")  # test/0 → test_0

    # 构造测试文件: 导入函数 + 运行 check
    test_file_content = (
        f"from {entry_point} import {entry_point}\n\n"
        f"{test_code}\n\n"
        f"check({entry_point})\n"
    )

    # 构造 Agent prompt
    agent_prompt = (
        f"Complete the following Python function. "
        f"Create a file called `{entry_point}.py` with the full implementation:\n\n"
        f"```python\n{prompt_code}```\n\n"
        f"Implement the function body according to the docstring. "
        f"Only write the function definition and any necessary imports."
    )

    return {
        "name": f"humaneval_{safe_name}",
        "description": f"HumanEval {task_id}: {entry_point}",
        "prompt": agent_prompt,
        "category": "code_gen",
        "difficulty": "medium",
        "expected_file": f"{entry_point}.py",
        "context": {
            "initial_files": {
                f"test_{entry_point}.py": test_file_content,
            }
        },
        "reference": canonical_solution.strip() if canonical_solution else None,
        "rubric": STANDARD_RUBRIC,
        "rule_checks": [
            {
                "name": "syntax_check",
                "check_type": "syntax_valid",
                "params": {"path": f"{entry_point}.py"},
                "critical": True,
            },
            {
                "name": "file_created",
                "check_type": "file_exists",
                "params": {"path": f"{entry_point}.py"},
            },
            {
                "name": "tests_pass",
                "check_type": "test_pass",
                "params": {"command": f"python test_{entry_point}.py"},
                "critical": True,
            },
        ],
        "tags": ["humaneval", "benchmark", "code-completion"],
        "max_iterations": 5,
        "timeout_seconds": 120,
    }


def download_and_convert_humaneval(count: int, seed: int) -> dict[str, Any]:
    """下载 HumanEval 数据集并转换格式。

    Args:
        count: 要选取的题目数量（最多 164）
        seed: 随机种子

    Returns:
        转换后的数据集字典
    """
    print(f"[HumanEval] Downloading from {HUMANEVAL_URL} ...")
    text = download_text(HUMANEVAL_URL)
    items = parse_jsonl(text)
    print(f"[HumanEval] Loaded {len(items)} problems")

    # 采样
    count = min(count, len(items))
    rng = random.Random(seed)
    sampled = rng.sample(items, count)

    # 转换
    tasks = [convert_humaneval_task(item) for item in sampled]

    return {
        "dataset_name": "humaneval_subset",
        "version": "1.0",
        "description": (
            f"HumanEval 子集 — 从 OpenAI HumanEval 164 题中随机抽取 {count} 题。"
            f" 每题包含函数签名、docstring 和单元测试。"
        ),
        "source": "https://github.com/openai/human-eval",
        "tasks": tasks,
    }


# ==================== MBPP 转换 ====================


def extract_function_name(code: str) -> str | None:
    """从 Python 代码中提取第一个函数名。

    Args:
        code: Python 源代码

    Returns:
        函数名，或 None 如果无法提取
    """
    match = re.search(r"^def\s+(\w+)\s*\(", code, re.MULTILINE)
    return match.group(1) if match else None


def convert_mbpp_task(item: dict[str, Any]) -> dict[str, Any]:
    """将 MBPP 原始数据转换为 TaskDefinition 格式。

    MBPP 格式:
        task_id: 整数
        text: 问题描述
        code: 参考解答
        test_list: ["assert ...", "assert ...", "assert ..."]
        test_setup_code: 设置代码（通常为空）

    转换策略:
    - Agent 需要创建 solution.py 文件
    - 预置 test_solution.py 测试文件（from solution import * + asserts）
    - test_pass 规则校验测试是否通过
    """
    task_id: int = item["task_id"]
    text: str = item["text"]
    code: str = item.get("code", "")
    test_list: list[str] = item.get("test_list", [])
    test_setup: str = item.get("test_setup_code", "")

    # 构造测试文件
    test_lines: list[str] = []
    if test_setup:
        test_lines.append(test_setup)
        test_lines.append("")
    test_lines.append("from solution import *")
    test_lines.append("")
    test_lines.extend(test_list)
    test_lines.append("")
    test_file_content = "\n".join(test_lines)

    # 构造 Agent prompt
    tests_text = "\n".join(f"  {t}" for t in test_list)
    agent_prompt = (
        f"Write a Python solution for the following problem. "
        f"Create a file called `solution.py`:\n\n"
        f"{text}\n\n"
        f"Your code should pass these tests:\n{tests_text}"
    )

    # 尝试提取难度（MBPP 没有直接的难度字段，用题号简单分类）
    difficulty = "easy" if task_id <= 200 else "medium"

    return {
        "name": f"mbpp_{task_id}",
        "description": f"MBPP {task_id}: {text[:80]}...",
        "prompt": agent_prompt,
        "category": "code_gen",
        "difficulty": difficulty,
        "expected_file": "solution.py",
        "context": {
            "initial_files": {
                "test_solution.py": test_file_content,
            }
        },
        "reference": code.strip() if code else None,
        "rubric": STANDARD_RUBRIC,
        "rule_checks": [
            {
                "name": "syntax_check",
                "check_type": "syntax_valid",
                "params": {"path": "solution.py"},
                "critical": True,
            },
            {
                "name": "file_created",
                "check_type": "file_exists",
                "params": {"path": "solution.py"},
            },
            {
                "name": "tests_pass",
                "check_type": "test_pass",
                "params": {"command": "python test_solution.py"},
                "critical": True,
            },
        ],
        "tags": ["mbpp", "benchmark", "code-generation"],
        "max_iterations": 5,
        "timeout_seconds": 120,
    }


def download_and_convert_mbpp(count: int, seed: int) -> dict[str, Any]:
    """下载 MBPP 数据集并转换格式。

    只选取 task_id 在 11-510 范围内的测试集题目。

    Args:
        count: 要选取的题目数量
        seed: 随机种子

    Returns:
        转换后的数据集字典
    """
    print(f"[MBPP] Downloading from {MBPP_URL} ...")
    text = download_text(MBPP_URL)
    items = parse_jsonl(text)
    print(f"[MBPP] Loaded {len(items)} problems")

    # 只取测试集（task_id 11-510），且过滤掉没有 test_list 的条目
    test_items = [
        item
        for item in items
        if 11 <= item.get("task_id", 0) <= 510 and item.get("test_list")
    ]
    print(f"[MBPP] Filtered to {len(test_items)} test-set problems (IDs 11-510)")

    # 采样
    count = min(count, len(test_items))
    rng = random.Random(seed)
    sampled = rng.sample(test_items, count)

    # 转换
    tasks = [convert_mbpp_task(item) for item in sampled]

    return {
        "dataset_name": "mbpp_subset",
        "version": "1.0",
        "description": (
            f"MBPP 子集 — 从 Google MBPP 测试集（IDs 11-510）中随机抽取 {count} 题。"
            f" 每题包含问题描述和 assert 测试用例。"
        ),
        "source": "https://github.com/google-research/google-research/tree/master/mbpp",
        "tasks": tasks,
    }


# ==================== 主入口 ====================


def main() -> int:
    """主入口函数。

    Returns:
        退出码 (0=成功, 1=失败)
    """
    parser = argparse.ArgumentParser(
        description="下载并转换标准 Coding Agent 评测基准数据集"
    )
    parser.add_argument(
        "--count",
        type=int,
        default=30,
        help="每个数据集选取的题目数量（默认 30）",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=12345,
        help="随机种子（默认 12345，保证可复现）",
    )
    parser.add_argument(
        "--dataset",
        choices=["humaneval", "mbpp", "both"],
        default="both",
        help="选择下载的数据集（默认 both）",
    )
    parser.add_argument(
        "--output-dir",
        type=str,
        default=str(OUTPUT_DIR),
        help=f"输出目录（默认 {OUTPUT_DIR}）",
    )
    args = parser.parse_args()

    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    datasets_to_download: list[str] = (
        ["humaneval", "mbpp"] if args.dataset == "both" else [args.dataset]
    )

    success = True

    for ds_name in datasets_to_download:
        try:
            if ds_name == "humaneval":
                dataset = download_and_convert_humaneval(args.count, args.seed)
            else:
                dataset = download_and_convert_mbpp(args.count, args.seed)

            out_path = output_dir / f"{dataset['dataset_name']}.json"
            out_path.write_text(
                json.dumps(dataset, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            print(f"[{ds_name.upper()}] Wrote {len(dataset['tasks'])} tasks to {out_path}")
        except Exception as e:
            print(f"[{ds_name.upper()}] ERROR: {e}", file=sys.stderr)
            success = False

    if success:
        print("\nDone! Datasets saved to:", output_dir)
        return 0
    else:
        print("\nSome datasets failed to download. Check errors above.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
