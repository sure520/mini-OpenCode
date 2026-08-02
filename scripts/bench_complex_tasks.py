"""P3 复杂任务完成率基准（☁️ 云端：完整 Agent 环路 + 真实 LLM）。

标准评测集：10 个多步编码任务（实现/修 bug/重构/CLI），每任务独立
project_dir + checkpoint 文件 + thread_id，并发 2 会话执行（4C/8G 约束）。
判定为确定性验证脚本（pytest / 行为断言），完成率目标 ≥ 70%。

用法（激活 .venv 后在仓库根目录）::

    python scripts/bench_complex_tasks.py [--concurrency 2] [--only task1,task2]

结果写入 ``evaluation_results/cloud/complex_task_completion.json``。
"""

from __future__ import annotations

import argparse
import asyncio
import json
import platform
import shutil
import sys
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
RESULT_PATH = REPO_ROOT / "evaluation_results/cloud/complex_task_completion.json"
BENCH_ROOT = Path.home() / ".mini-opencode-bench"
TARGET_RATE = 0.70
TASK_TIMEOUT = 720


@dataclass
class Task:
    name: str
    prompt: str
    verify: str
    seeds: dict[str, str] = field(default_factory=dict)


TASKS: list[Task] = [
    Task(
        name="stack_impl",
        prompt=(
            "In the project root, create a file stack.py implementing a class Stack with "
            "methods push(item), pop(), peek(), is_empty() and size(). pop() and peek() must "
            "raise IndexError when the stack is empty. Also create test_stack.py with pytest "
            "tests covering all methods, and run the tests to make sure they pass."
        ),
        verify="""
import stack
s = stack.Stack()
assert s.is_empty() and s.size() == 0
s.push(1); s.push(2); s.push(3)
assert s.size() == 3 and s.peek() == 3
assert s.pop() == 3 and s.pop() == 2 and s.pop() == 1
assert s.is_empty()
for method in ("pop", "peek"):
    try:
        getattr(stack.Stack(), method)()
    except IndexError:
        pass
    else:
        raise AssertionError(f"{method} on empty stack must raise IndexError")
print("OK")
""",
    ),
    Task(
        name="bugfix_discount",
        prompt=(
            "The file discount.py in the project root has a bug: the pytest suite "
            "test_discount.py fails. Run the tests, find the bug and fix discount.py so all "
            "tests pass. Do NOT modify test_discount.py."
        ),
        seeds={
            "discount.py": (
                "def final_price(price: float, discount_percent: float) -> float:\n"
                "    if discount_percent < 0 or discount_percent > 100:\n"
                "        raise ValueError('invalid discount')\n"
                "    return price * discount_percent / 100\n"
            ),
            "test_discount.py": (
                "import pytest\n"
                "from discount import final_price\n\n\n"
                "def test_quarter_off():\n"
                "    assert final_price(200, 25) == 150.0\n\n\n"
                "def test_no_discount():\n"
                "    assert final_price(80, 0) == 80.0\n\n\n"
                "def test_full_discount():\n"
                "    assert final_price(50, 100) == 0.0\n\n\n"
                "def test_invalid_discount():\n"
                "    with pytest.raises(ValueError):\n"
                "        final_price(10, 101)\n"
            ),
        },
        verify="""
import hashlib, subprocess, sys
expected = "{TEST_HASH:test_discount.py}"
actual = hashlib.sha256(open("test_discount.py", "rb").read()).hexdigest()
assert actual == expected, "test_discount.py was modified"
proc = subprocess.run([sys.executable, "-m", "pytest", "test_discount.py", "-q"])
assert proc.returncode == 0
print("OK")
""",
    ),
    Task(
        name="csv_report",
        prompt=(
            "The project root contains data.csv with header 'category,amount'. Create "
            "report.py with a function summarize(csv_path) that returns a dict mapping each "
            "category to the sum of its amounts as float. Rows with a missing category, a "
            "missing amount or a non-numeric amount must be skipped. Verify your "
            "implementation against data.csv before finishing."
        ),
        seeds={
            "data.csv": (
                "category,amount\n"
                "food,12.5\n"
                "travel,100\n"
                "food,7.5\n"
                "office,abc\n"
                ",30\n"
                "travel,50.25\n"
                "office,19.75\n"
                "office,\n"
            ),
        },
        verify="""
from report import summarize
result = summarize("data.csv")
assert result == {"food": 20.0, "travel": 150.25, "office": 19.75}, result
print("OK")
""",
    ),
    Task(
        name="lru_cache",
        prompt=(
            "Create lru.py in the project root implementing class LRUCache(capacity) with "
            "get(key) and put(key, value). get returns -1 when the key is missing. put "
            "evicts the least-recently-used entry when capacity is exceeded; both get and "
            "put count as use of a key. Write test_lru.py with pytest tests and run them."
        ),
        verify="""
from lru import LRUCache
c = LRUCache(2)
c.put(1, 1); c.put(2, 2)
assert c.get(1) == 1
c.put(3, 3)
assert c.get(2) == -1
assert c.get(1) == 1 and c.get(3) == 3
c.put(4, 4)
assert c.get(1) == -1
assert c.get(3) == 3 and c.get(4) == 4
print("OK")
""",
    ),
    Task(
        name="refactor_shapes",
        prompt=(
            "shapes.py in the project root duplicates the same argument-validation logic in "
            "three functions. Refactor shapes.py so the shared validation lives in a single "
            "helper function named _validate_positive, used by all three public functions. "
            "The pytest suite test_shapes.py must still pass; do NOT modify test_shapes.py."
        ),
        seeds={
            "shapes.py": (
                "import math\n\n\n"
                "def area_circle(radius):\n"
                "    if not isinstance(radius, (int, float)) or isinstance(radius, bool):\n"
                "        raise TypeError('radius must be a number')\n"
                "    if radius <= 0:\n"
                "        raise ValueError('radius must be positive')\n"
                "    return math.pi * radius * radius\n\n\n"
                "def area_square(side):\n"
                "    if not isinstance(side, (int, float)) or isinstance(side, bool):\n"
                "        raise TypeError('side must be a number')\n"
                "    if side <= 0:\n"
                "        raise ValueError('side must be positive')\n"
                "    return side * side\n\n\n"
                "def perimeter_rectangle(width, height):\n"
                "    if not isinstance(width, (int, float)) or isinstance(width, bool):\n"
                "        raise TypeError('width must be a number')\n"
                "    if width <= 0:\n"
                "        raise ValueError('width must be positive')\n"
                "    if not isinstance(height, (int, float)) or isinstance(height, bool):\n"
                "        raise TypeError('height must be a number')\n"
                "    if height <= 0:\n"
                "        raise ValueError('height must be positive')\n"
                "    return 2 * (width + height)\n"
            ),
            "test_shapes.py": (
                "import math\n"
                "import pytest\n"
                "import shapes\n\n\n"
                "def test_area_circle():\n"
                "    assert shapes.area_circle(2) == pytest.approx(4 * math.pi)\n\n\n"
                "def test_area_square():\n"
                "    assert shapes.area_square(3) == 9\n\n\n"
                "def test_perimeter_rectangle():\n"
                "    assert shapes.perimeter_rectangle(2, 5) == 14\n\n\n"
                "@pytest.mark.parametrize('func,args', [\n"
                "    (shapes.area_circle, (0,)),\n"
                "    (shapes.area_square, (-1,)),\n"
                "    (shapes.perimeter_rectangle, (2, 0)),\n"
                "])\n"
                "def test_rejects_non_positive(func, args):\n"
                "    with pytest.raises(ValueError):\n"
                "        func(*args)\n\n\n"
                "@pytest.mark.parametrize('func,args', [\n"
                "    (shapes.area_circle, ('x',)),\n"
                "    (shapes.area_square, (True,)),\n"
                "    (shapes.perimeter_rectangle, (2, None)),\n"
                "])\n"
                "def test_rejects_non_number(func, args):\n"
                "    with pytest.raises(TypeError):\n"
                "        func(*args)\n"
            ),
        },
        verify="""
import hashlib, subprocess, sys
expected = "{TEST_HASH:test_shapes.py}"
actual = hashlib.sha256(open("test_shapes.py", "rb").read()).hexdigest()
assert actual == expected, "test_shapes.py was modified"
source = open("shapes.py", encoding="utf-8").read()
assert "_validate_positive" in source, "helper _validate_positive not found"
proc = subprocess.run([sys.executable, "-m", "pytest", "test_shapes.py", "-q"])
assert proc.returncode == 0
print("OK")
""",
    ),
    Task(
        name="todo_cli",
        prompt=(
            "Create todo.py in the project root: a CLI persisting tasks to todos.json in "
            "the current working directory. Commands: `python todo.py add <text>` appends "
            "{\"id\": <next int starting at 1>, \"text\": <text>, \"done\": false}; "
            "`python todo.py list` prints each task's text on its own line; "
            "`python todo.py done <id>` sets that task's done flag to true. todos.json "
            "must contain a JSON array. Test the three commands yourself before finishing."
        ),
        verify="""
import json, subprocess, sys, os
# 代理可能在自测时已写入 todos.json，核验前重置为干净状态。
if os.path.exists("todos.json"):
    os.remove("todos.json")
run = lambda *a: subprocess.run([sys.executable, "todo.py", *a], capture_output=True, text=True)
assert run("add", "buy milk").returncode == 0
assert run("add", "write report").returncode == 0
data = json.load(open("todos.json"))
assert [t["id"] for t in data] == [1, 2]
assert data[0]["text"] == "buy milk" and data[0]["done"] is False
out = run("list").stdout
assert "buy milk" in out and "write report" in out
assert run("done", "1").returncode == 0
data = json.load(open("todos.json"))
assert data[0]["done"] is True and data[1]["done"] is False
print("OK")
""",
    ),
    Task(
        name="rate_limiter",
        prompt=(
            "Create limiter.py in the project root implementing class "
            "RateLimiter(max_calls, window_seconds, clock=time.monotonic) with a method "
            "allow() -> bool using a sliding window: it returns True and records the call "
            "if fewer than max_calls calls happened within the last window_seconds "
            "(strictly: timestamps > now - window_seconds), else False without recording. "
            "The injectable clock parameter must be used for all time reads. Write "
            "test_limiter.py using a fake clock and run it."
        ),
        verify="""
from limiter import RateLimiter
now = [0.0]
rl = RateLimiter(2, 10, clock=lambda: now[0])
assert rl.allow() is True
assert rl.allow() is True
assert rl.allow() is False
now[0] = 5.0
assert rl.allow() is False
now[0] = 10.5
assert rl.allow() is True
print("OK")
""",
    ),
    Task(
        name="roman_numerals",
        prompt=(
            "Create roman.py in the project root with to_roman(n: int) -> str and "
            "from_roman(s: str) -> int supporting 1..3999 with standard subtractive "
            "notation (IV, IX, XL, XC, CD, CM). to_roman must raise ValueError outside "
            "1..3999. Write test_roman.py with pytest tests including round-trips and run "
            "them."
        ),
        verify="""
from roman import to_roman, from_roman
cases = {1: "I", 4: "IV", 9: "IX", 14: "XIV", 40: "XL", 90: "XC",
         400: "CD", 944: "CMXLIV", 1994: "MCMXCIV", 3999: "MMMCMXCIX"}
for n, s in cases.items():
    assert to_roman(n) == s, (n, to_roman(n))
    assert from_roman(s) == n, (s, from_roman(s))
for n in range(1, 4000, 7):
    assert from_roman(to_roman(n)) == n
for bad in (0, 4000, -3):
    try:
        to_roman(bad)
    except ValueError:
        pass
    else:
        raise AssertionError("expected ValueError")
print("OK")
""",
    ),
    Task(
        name="word_frequency",
        prompt=(
            "Create wordfreq.py in the project root with top_k(text: str, k: int) -> "
            "list[tuple[str, int]]: lowercase the text, extract words with the regex "
            "[a-z0-9]+ after lowercasing, count occurrences, and return the k most common "
            "as (word, count) tuples sorted by count descending, ties broken "
            "alphabetically. Write test_wordfreq.py and run it."
        ),
        verify="""
from wordfreq import top_k
text = "The cat and the dog. THE CAT! A dog chased a cat; dog?"
assert top_k(text, 3) == [("cat", 3), ("dog", 3), ("the", 3)]
assert top_k(text, 5) == [("cat", 3), ("dog", 3), ("the", 3), ("a", 2), ("and", 1)]
assert top_k("", 3) == []
print("OK")
""",
    ),
    Task(
        name="matrix_ops",
        prompt=(
            "Create matrix.py in the project root with transpose(m) returning the "
            "transposed matrix (list of lists) and multiply(a, b) returning the matrix "
            "product; multiply must raise ValueError when the inner dimensions do not "
            "match. Write test_matrix.py with pytest tests and run them."
        ),
        verify="""
from matrix import transpose, multiply
assert transpose([[1, 2, 3], [4, 5, 6]]) == [[1, 4], [2, 5], [3, 6]]
assert multiply([[1, 2], [3, 4]], [[5, 6], [7, 8]]) == [[19, 22], [43, 50]]
assert multiply([[1, 2, 3]], [[1], [2], [3]]) == [[14]]
try:
    multiply([[1, 2]], [[1, 2]])
except ValueError:
    pass
else:
    raise AssertionError("expected ValueError for dimension mismatch")
print("OK")
""",
    ),
]


def _prepare_workdir(task: Task, run_dir: Path) -> Path:
    workdir = run_dir / task.name
    workdir.mkdir(parents=True, exist_ok=True)
    import hashlib

    verify_src = task.verify
    for name, content in task.seeds.items():
        (workdir / name).write_text(content, encoding="utf-8")
        digest = hashlib.sha256(content.encode("utf-8")).hexdigest()
        verify_src = verify_src.replace("{TEST_HASH:%s}" % name, digest)
    (workdir / "_bench_verify.py").write_text(verify_src, encoding="utf-8")
    return workdir


async def _run_task(
    task: Task, run_dir: Path, semaphore: asyncio.Semaphore
) -> dict[str, object]:
    async with semaphore:
        workdir = _prepare_workdir(task, run_dir)
        task_spec = {
            "prompt": task.prompt,
            "checkpoint_path": str(workdir / ".bench_checkpoint.sqlite"),
            "thread_id": f"bench-{task.name}-{uuid.uuid4().hex[:8]}",
            "timeout": TASK_TIMEOUT,
        }
        spec_path = workdir / "_bench_task.json"
        spec_path.write_text(json.dumps(task_spec), encoding="utf-8")

        import os

        env = dict(os.environ)
        env["PROJECT_ROOT"] = str(workdir)
        env["LANGSMITH_TRACING"] = "false"
        env.setdefault("LANGCHAIN_TRACING_V2", "false")

        start = time.perf_counter()
        agent_log = workdir / "_bench_agent.log"
        with agent_log.open("wb") as log_fh:
            proc = await asyncio.create_subprocess_exec(
                sys.executable,
                str(REPO_ROOT / "scripts/bench_task_runner.py"),
                "--task-json",
                str(spec_path),
                cwd=str(REPO_ROOT),
                env=env,
                stdout=log_fh,
                stderr=log_fh,
            )
            try:
                agent_rc = await asyncio.wait_for(proc.wait(), timeout=TASK_TIMEOUT + 60)
            except asyncio.TimeoutError:
                proc.kill()
                await proc.wait()
                agent_rc = -9
        duration = time.perf_counter() - start

        verify_rc = -1
        verify_out = ""
        if agent_rc == 0:
            vproc = await asyncio.create_subprocess_exec(
                sys.executable,
                "_bench_verify.py",
                cwd=str(workdir),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
            )
            out, _ = await vproc.communicate()
            verify_rc = vproc.returncode or 0
            verify_out = out.decode("utf-8", errors="replace")[-500:]

        passed = agent_rc == 0 and verify_rc == 0
        status = "PASS" if passed else "FAIL"
        print(f"[{status}] {task.name} agent_rc={agent_rc} verify_rc={verify_rc} {duration:.0f}s")
        return {
            "name": task.name,
            "passed": passed,
            "agent_exit_code": agent_rc,
            "verify_exit_code": verify_rc,
            "duration_s": round(duration, 1),
            "verify_output": verify_out.strip(),
            "workdir": str(workdir),
        }


async def run_bench(concurrency: int, only: set[str] | None) -> dict[str, object]:
    run_id = datetime.now().strftime("%Y%m%d_%H%M%S")
    run_dir = BENCH_ROOT / run_id
    run_dir.mkdir(parents=True, exist_ok=True)

    tasks = [t for t in TASKS if only is None or t.name in only]
    semaphore = asyncio.Semaphore(concurrency)
    results = await asyncio.gather(*(_run_task(t, run_dir, semaphore) for t in tasks))

    passed = sum(1 for r in results if r["passed"])
    rate = passed / len(results) if results else 0.0
    return {
        "metric": "complex_task_completion_rate",
        "target": TARGET_RATE,
        "total": len(results),
        "passed": passed,
        "rate": round(rate, 3),
        "concurrency": concurrency,
        "task_timeout_s": TASK_TIMEOUT,
        "environment": f"{platform.system()} {platform.machine()}, cloud Linux 4C/8G",
        "model_config": "config.yaml models.agent_modes.coding (deepseek-chat primary)",
        "run_dir": str(run_dir),
        "measured_at": datetime.now().isoformat(timespec="seconds"),
        "achieved": rate >= TARGET_RATE,
        "tasks": list(results),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--concurrency", type=int, default=2)
    parser.add_argument("--only", type=str, default=None, help="comma separated task names")
    parser.add_argument("--keep-workdirs", action="store_true")
    args = parser.parse_args()

    only = set(args.only.split(",")) if args.only else None
    report = asyncio.run(run_bench(args.concurrency, only))

    RESULT_PATH.parent.mkdir(parents=True, exist_ok=True)
    RESULT_PATH.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(
        f"\ncompletion rate: {report['rate']:.0%} ({report['passed']}/{report['total']}), "
        f"target {TARGET_RATE:.0%} -> {'ACHIEVED' if report['achieved'] else 'NOT MET'}"
    )
    print(f"report: {RESULT_PATH}")

    if not args.keep_workdirs and report["achieved"]:
        shutil.rmtree(report["run_dir"], ignore_errors=True)
    return 0 if report["achieved"] else 1


if __name__ == "__main__":
    sys.exit(main())
