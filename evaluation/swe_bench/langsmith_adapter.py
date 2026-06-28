"""LangSmith adapter for SWE-bench results.

Converts SWE-bench instances and results to LangSmith-compatible format
for dataset creation, evaluation, and trajectory analysis.

Dependencies:
    - langsmith>=0.3.11

Usage::

    from evaluation.swe_bench.langsmith_adapter import (
        instance_to_langsmith_example,
        result_to_langsmith_output,
        export_results_to_langsmith,
    )
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import structlog

logger = structlog.get_logger(__name__)


def instance_to_langsmith_example(
    instance: Any,  # SWEBenchInstance
) -> dict[str, Any]:
    """Convert a SWEBenchInstance to a LangSmith Example.

    LangSmith Example structure::

        {
            "inputs": { "prompt": ..., "repo": ..., "version": ... },
            "outputs": { "reference_patch": ..., "test_patch": ... },
            "metadata": { "instance_id": ..., "difficulty": ..., ... },
        }

    Args:
        instance: A SWEBenchInstance object.

    Returns:
        A LangSmith Example dict.
    """
    inputs: dict[str, Any] = {
        "prompt": instance.problem_statement,
        "repo": instance.repo,
        "version": instance.version,
        "base_commit": instance.base_commit,
    }

    outputs: dict[str, Any] = {
        "reference_patch": instance.patch,
        "test_patch": instance.test_patch,
        "fail_to_pass": instance.fail_to_pass,
        "pass_to_pass": instance.pass_to_pass,
    }

    metadata: dict[str, Any] = {
        "instance_id": instance.instance_id,
        "difficulty": instance.difficulty,
        "repo": instance.repo,
        "version": instance.version,
    }

    return {
        "inputs": inputs,
        "outputs": outputs,
        "metadata": metadata,
    }


def result_to_langsmith_output(
    result: Any,  # SWEBenchResult
) -> dict[str, Any]:
    """Convert a SWEBenchResult to LangSmith evaluation output format.

    Args:
        result: A SWEBenchResult object.

    Returns:
        A dict suitable for LangSmith evaluation outputs.
    """
    output: dict[str, Any] = {
        "resolved": result.resolved,
        "agent_output": result.agent_output,
        "agent_patch": result.agent_patch,
        "tool_trace": result.tool_trace,
        "elapsed_ms": result.elapsed_ms,
    }

    # Add trajectory metrics if available
    if result.trajectory:
        output["trajectory"] = result.trajectory

    # Add judge scores if available
    if result.judge_scores:
        output["judge_scores"] = result.judge_scores
        output["judge_reasoning"] = result.judge_reasoning

    # Add trajectory match score if available
    if result.trajectory_match_score is not None:
        output["trajectory_match_score"] = result.trajectory_match_score

    # Add rule check results if available
    if result.rule_check_results:
        output["rule_check_results"] = result.rule_check_results

    # Add test results
    output["fail_to_pass_results"] = [
        {"test_name": r.test_name, "passed": r.passed}
        for r in result.fail_to_pass_results
    ]
    output["pass_to_pass_results"] = [
        {"test_name": r.test_name, "passed": r.passed}
        for r in result.pass_to_pass_results
    ]

    return output


def create_langsmith_dataset(
    instances: list[Any],
    dataset_name: str = "SWE-bench Verified",
) -> str:
    """Create a LangSmith Dataset from SWE-bench instances.

    Args:
        instances: List of SWEBenchInstance objects.
        dataset_name: Name for the LangSmith dataset.

    Returns:
        The LangSmith dataset ID.

    Raises:
        ImportError: If langsmith is not installed.
    """
    try:
        from langsmith import Client
    except ImportError:
        raise ImportError(
            "langsmith not installed. Run: uv pip install langsmith"
        ) from None

    client = Client()

    # Create or get dataset
    try:
        dataset = client.create_dataset(dataset_name)
        logger.info("langsmith.dataset_created", name=dataset_name, id=dataset.id)
    except Exception:
        # Dataset might already exist
        dataset = client.read_dataset(dataset_name=dataset_name)
        logger.info("langsmith.dataset_exists", name=dataset_name, id=dataset.id)

    # Add examples
    examples_added = 0
    for instance in instances:
        example = instance_to_langsmith_example(instance)
        try:
            client.create_example(
                inputs=example["inputs"],
                outputs=example["outputs"],
                metadata=example["metadata"],
                dataset_id=dataset.id,
            )
            examples_added += 1
        except Exception as e:
            logger.warning(
                "langsmith.example_failed",
                instance_id=instance.instance_id,
                error=str(e),
            )

    logger.info(
        "langsmith.dataset_populated",
        dataset_id=str(dataset.id),
        examples_added=examples_added,
    )

    return str(dataset.id)


def export_results_to_langsmith(
    results: list[Any],
    project_name: str = "SWE-bench Evaluation",
) -> None:
    """Export SWE-bench results to LangSmith for analysis.

    Creates LangSmith runs for each result, including trajectory data
    and evaluation metrics.

    Args:
        results: List of SWEBenchResult objects.
        project_name: LangSmith project name.

    Raises:
        ImportError: If langsmith is not installed.
    """
    try:
        from langsmith import Client
    except ImportError:
        raise ImportError(
            "langsmith not installed. Run: uv pip install langsmith"
        ) from None

    client = Client()

    for result in results:
        run_name = f"swe_bench_{result.instance_id}"

        # Convert result to LangSmith output
        output = result_to_langsmith_output(result)

        try:
            client.create_run(
                name=run_name,
                run_type="chain",
                inputs={"instance_id": result.instance_id},
                outputs=output,
                project_name=project_name,
                tags=["swe-bench", "evaluation"],
            )
            logger.info(
                "langsmith.run_created",
                instance_id=result.instance_id,
                resolved=result.resolved,
            )
        except Exception as e:
            logger.error(
                "langsmith.run_failed",
                instance_id=result.instance_id,
                error=str(e),
            )


def results_to_json(
    results: list[Any],
    output_path: Path | str,
) -> None:
    """Export SWE-bench results to a JSON file.

    Args:
        results: List of SWEBenchResult objects.
        output_path: Path to write the JSON file.
    """
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    data = [result.to_dict() for result in results]

    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)

    logger.info(
        "swe_bench.results_exported_json",
        path=str(output_path),
        count=len(results),
    )
