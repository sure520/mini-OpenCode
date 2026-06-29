"""PRDBench evaluator — scoring and report parsing.

Handles two evaluation modes:
1. **Agent-as-Judge**: Uses the coding agent to run tests and generate a
   scoring report in JSONL format (matching PRDBench's official approach).
2. **Programmatic**: Runs unit tests directly via pytest and checks
   file existence for quick automated metrics.

The final score is ``total_score / metric_count / 2`` (max 2 per metric).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import structlog

from evaluation.prdbench.models import PRDMetric, PRDMetricResult

logger = structlog.get_logger(__name__)

# The evaluation prompt template sent to the Agent-as-Judge.
_EVAL_PROMPT_TEMPLATE = """\
Please evaluate the implementation at {workspace_path} by running its tests \
and generating an evaluation report.

### Path Instructions
- Project code: {workspace_path}/src/
- Evaluation criteria: {workspace_path}/evaluation/detailed_test_plan.json
- Save report to: {workspace_path}/reports/round1.jsonl

### Scoring Rules
- Score each metric 0, 1, or 2 based on expected_output rubric
- 2 = fully meets, 1 = partially meets, 0 = does not meet
- Run tests exactly as specified in detailed_test_plan.json
- If code fails to run or adapt to the interface, give score 0

### Output Format
Save as JSONL (one JSON object per line) to reports/round1.jsonl:
{{"metric": "...", "description": "...", "score": N, "explanation": "..."}}
"""


def build_eval_prompt(workspace_path: str | Path) -> str:
    """Build the evaluation prompt for Agent-as-Judge.

    Args:
        workspace_path: Path to the task workspace.

    Returns:
        Evaluation prompt string.
    """
    return _EVAL_PROMPT_TEMPLATE.format(workspace_path=str(workspace_path))


def parse_score_report(report_path: str | Path) -> list[PRDMetricResult]:
    """Parse a PRDBench evaluation report JSONL file.

    Supports three formats:
    1. JSON array ``[{...}, {...}]``
    2. JSONL (one JSON object per line)
    3. Multi-line JSON objects (brace-matching extraction)

    Args:
        report_path: Path to the report file.

    Returns:
        List of :class:`PRDMetricResult` objects.
    """
    path = Path(report_path)
    if not path.exists():
        logger.warning("prdbench.report_not_found", path=str(path))
        return []

    content = path.read_text(encoding="utf-8").strip()
    if not content:
        return []

    items: list[dict[str, Any]] = []

    # Format 1: JSON array
    if content.startswith("[") and content.endswith("]"):
        try:
            items = json.loads(content)
        except json.JSONDecodeError:
            logger.warning("prdbench.report_parse_error", path=str(path))
            return []

    # Format 2: JSONL (one JSON per line)
    elif _is_jsonl(content):
        for line in content.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
                if isinstance(obj, dict) and "score" in obj:
                    items.append(obj)
            except json.JSONDecodeError:
                continue

    # Format 3: Multi-line JSON objects
    else:
        items = _extract_json_objects(content)

    results: list[PRDMetricResult] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        if "metric" not in item or "score" not in item:
            continue
        score = item["score"]
        if not isinstance(score, (int, float)):
            try:
                score = int(score)
            except (ValueError, TypeError):
                score = 0
        results.append(
            PRDMetricResult(
                metric=str(item["metric"]),
                score=max(0, min(2, int(score))),
                explanation=str(item.get("explanation", "")),
            )
        )

    return results


def calculate_score(metric_results: list[PRDMetricResult]) -> tuple[int, int, float]:
    """Calculate the normalized score from metric results.

    Score formula: ``total_score / metric_count / 2``

    Args:
        metric_results: List of per-metric results.

    Returns:
        Tuple of (total_score, metric_count, normalized_score).
    """
    if not metric_results:
        return 0, 0, 0.0

    total_score = sum(r.score for r in metric_results)
    metric_count = len(metric_results)
    max_possible = metric_count * 2
    normalized = total_score / max_possible if max_possible > 0 else 0.0

    return total_score, metric_count, round(normalized, 4)


def check_unit_tests(workspace_path: str | Path) -> tuple[bool, str]:
    """Run pytest in the workspace and return (passed, output).

    Args:
        workspace_path: Path to the task workspace.

    Returns:
        Tuple of (all_passed, test_output).
    """
    import subprocess

    workspace = Path(workspace_path)
    test_dir = workspace / "evaluation" / "tests"

    if not test_dir.exists() or not any(test_dir.glob("test_*.py")):
        return False, "No test files found in evaluation/tests/"

    try:
        proc = subprocess.run(
            ["python", "-m", "pytest", str(test_dir), "-v", "--tb=short"],
            cwd=str(workspace),
            capture_output=True,
            text=True,
            timeout=120,
        )
        output = proc.stdout + proc.stderr
        passed = proc.returncode == 0
        return passed, output
    except subprocess.TimeoutExpired:
        return False, "pytest timed out after 120s"
    except Exception as e:
        return False, f"pytest execution error: {e}"


def parse_score_from_agent_output(output: str) -> list[PRDMetricResult]:
    """Fallback: extract metric scores from agent text output.

    When the Agent-as-Judge does not create a report file, attempt to
    extract scoring information from its textual output.

    Args:
        output: The agent's text output from the evaluation phase.

    Returns:
        List of :class:`PRDMetricResult` objects (may be empty).
    """
    if not output:
        return []

    results: list[PRDMetricResult] = []

    # Strategy 1: Look for JSON objects in the output
    items = _extract_json_objects(output)
    for item in items:
        if isinstance(item, dict) and "metric" in item and "score" in item:
            score = item["score"]
            if not isinstance(score, (int, float)):
                try:
                    score = int(score)
                except (ValueError, TypeError):
                    score = 0
            results.append(
                PRDMetricResult(
                    metric=str(item["metric"]),
                    score=max(0, min(2, int(score))),
                    explanation=str(item.get("explanation", "")),
                )
            )

    if results:
        return results

    # Strategy 2: Look for JSON array in the output
    array_matches = re.findall(r'\[[\s\S]*?\]', output)
    for match in array_matches:
        try:
            arr = json.loads(match)
            if isinstance(arr, list):
                for item in arr:
                    if isinstance(item, dict) and "metric" in item and "score" in item:
                        score = item["score"]
                        if not isinstance(score, (int, float)):
                            try:
                                score = int(score)
                            except (ValueError, TypeError):
                                score = 0
                        results.append(
                            PRDMetricResult(
                                metric=str(item["metric"]),
                                score=max(0, min(2, int(score))),
                                explanation=str(item.get("explanation", "")),
                            )
                        )
                if results:
                    return results
        except json.JSONDecodeError:
            continue

    # Strategy 3: Look for "metric: X, score: N" patterns
    pattern = r'metric["\s:]+([^"\n,]+)[^\n]*score["\s:]+([012])'
    for m in re.finditer(pattern, output, re.IGNORECASE):
        results.append(
            PRDMetricResult(
                metric=m.group(1).strip(),
                score=max(0, min(2, int(m.group(2)))),
                explanation="Extracted from agent output",
            )
        )

    if results:
        return results

    # Strategy 4: Look for eval script output format
    # e.g., "✅ T1.1: Add dish - valid data - Score: 2/2"
    # or   "❌ T4.3: ... - Score: 0/2"
    eval_pattern = r'[✅❌]\s*(T\d+\.\d+)[:\s]+.*?Score:\s*([012])\s*/\s*2'
    for m in re.finditer(eval_pattern, output):
        results.append(
            PRDMetricResult(
                metric=m.group(1).strip(),
                score=max(0, min(2, int(m.group(2)))),
                explanation="Extracted from eval script output",
            )
        )

    return results


def check_file_exists(workspace_path: str | Path, filename: str) -> bool:
    """Check if a file exists in the workspace.

    Args:
        workspace_path: Path to the task workspace.
        filename: Relative filename to check.

    Returns:
        True if the file exists.
    """
    return (Path(workspace_path) / filename).exists()


def _is_jsonl(content: str) -> bool:
    """Check if content is valid JSONL (at least one valid JSON line)."""
    valid = 0
    for line in content.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            json.loads(line)
            valid += 1
        except json.JSONDecodeError:
            return False
    return valid > 0


def _extract_json_objects(content: str) -> list[dict[str, Any]]:
    """Extract top-level JSON objects from content using brace matching."""
    objects: list[dict[str, Any]] = []
    brace_depth = 0
    obj_start: int | None = None

    for i, c in enumerate(content):
        if c == "{":
            if brace_depth == 0:
                obj_start = i
            brace_depth += 1
        elif c == "}":
            brace_depth -= 1
            if brace_depth == 0 and obj_start is not None:
                obj_str = content[obj_start : i + 1]
                try:
                    obj = json.loads(obj_str)
                    if isinstance(obj, dict):
                        objects.append(obj)
                except json.JSONDecodeError:
                    pass
                obj_start = None

    return objects
