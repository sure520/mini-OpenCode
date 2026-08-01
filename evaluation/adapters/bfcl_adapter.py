"""BFCL adapter — Berkeley Function-Calling Leaderboard v3.

Bridges BFCL test cases to the mini-OpenCode evaluation harness in two ways:

1. **Signature conversion** — a BFCL ``function`` definition (JSON-Schema-ish
   ``parameters``) becomes a LangChain ``StructuredTool`` (via a JSON-schema
   ``args_schema``) so a tool-bound LLM can be asked to call it.
2. **AST-level checking** — the model's ``tool_calls`` are scored against the
   BFCL ``ground_truth`` by comparing function name, required parameters, and
   parameter values (with type-coercion equivalence), matching BFCL's own
   non-textual evaluation methodology.

Following ``tool_mapper.py``'s style, unsupported parameter types degrade to
``string`` with value-equivalence comparison; the degraded ratio is reported so
runs can flag when the schema mismatch is high (>10%).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

# BFCL JSON-Schema-ish types → JSON Schema types LangChain understands.
_TYPE_MAP: dict[str, str] = {
    "integer": "integer",
    "number": "number",
    "float": "number",
    "string": "string",
    "boolean": "boolean",
    "bool": "boolean",
    "array": "array",
    "list": "array",
    "tuple": "array",
    "dict": "object",
    "object": "object",
    "any": "string",
}

_DATASET_DIR = Path("evaluation/datasets/external/BFCL")
_SCENARIOS = ("simple", "multiple", "parallel", "irrelevance")


@dataclass
class BFCLCase:
    """A single BFCL test case.

    Attributes:
        case_id: BFCL id (e.g. ``simple_0``).
        scenario: One of simple / multiple / parallel / irrelevance.
        question: The user prompt (flattened to text).
        functions: The candidate function definitions (BFCL format).
        ground_truth: List of ``{func_name: {param: [allowed_values...]}}`` (empty
            for the irrelevance scenario, where no call is expected).
        degraded_params: Parameter paths whose type was degraded to string.
    """

    case_id: str
    scenario: str
    question: str
    functions: list[dict[str, Any]]
    ground_truth: list[dict[str, Any]] = field(default_factory=list)
    degraded_params: list[str] = field(default_factory=list)

    @property
    def expects_call(self) -> bool:
        """Whether a tool call is expected (False for irrelevance)."""
        return self.scenario != "irrelevance"


def _flatten_question(question: Any) -> str:
    """Flatten BFCL's ``[[{role, content}, ...]]`` question into user text."""
    parts: list[str] = []
    turns = question
    # BFCL wraps the message list in an outer list.
    if isinstance(turns, list) and turns and isinstance(turns[0], list):
        turns = turns[0]
    if isinstance(turns, list):
        for msg in turns:
            if isinstance(msg, dict) and msg.get("role") == "user":
                parts.append(str(msg.get("content", "")))
    return "\n".join(parts) if parts else str(question)


def bfcl_param_to_json_schema(
    param: dict[str, Any], degraded: list[str], path: str
) -> dict[str, Any]:
    """Convert a single BFCL parameter spec to a JSON-schema property.

    Unsupported/nested types degrade to ``string`` and the path is recorded in
    ``degraded``.
    """
    raw_type = str(param.get("type", "string")).lower()
    mapped = _TYPE_MAP.get(raw_type)
    schema: dict[str, Any] = {}
    if mapped is None:
        schema["type"] = "string"
        degraded.append(path)
    else:
        schema["type"] = mapped
    if param.get("description"):
        schema["description"] = param["description"]
    if "enum" in param:
        schema["enum"] = param["enum"]
    if mapped == "array" and isinstance(param.get("items"), dict):
        item_type = str(param["items"].get("type", "string")).lower()
        schema["items"] = {"type": _TYPE_MAP.get(item_type, "string")}
    return schema


def function_to_schema(func: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """Convert a BFCL function definition to a JSON-schema tool spec.

    Args:
        func: BFCL function dict with ``name`` / ``description`` / ``parameters``.

    Returns:
        ``(schema, degraded_params)`` where ``schema`` is an OpenAI-style tool
        schema and ``degraded_params`` lists parameters coerced to string.
    """
    degraded: list[str] = []
    params = func.get("parameters", {}) or {}
    props_in = params.get("properties", {}) or {}
    properties: dict[str, Any] = {}
    for pname, pspec in props_in.items():
        properties[pname] = bfcl_param_to_json_schema(
            pspec, degraded, f"{func.get('name', '?')}.{pname}"
        )
    schema = {
        "name": _sanitize_name(func.get("name", "unknown")),
        "description": func.get("description", ""),
        "parameters": {
            "type": "object",
            "properties": properties,
            "required": params.get("required", []),
        },
    }
    return schema, degraded


def _sanitize_name(name: str) -> str:
    """Make a BFCL function name a valid tool name (dots → underscores)."""
    return name.replace(".", "_").replace("-", "_")


def load_bfcl_cases(
    scenario: str, dataset_dir: Path = _DATASET_DIR
) -> list[BFCLCase]:
    """Load and pair BFCL question + gold-answer records for one scenario.

    Args:
        scenario: One of ``simple`` / ``multiple`` / ``parallel`` / ``irrelevance``.
        dataset_dir: Directory holding ``BFCL_v3_*.json`` files.

    Returns:
        A list of :class:`BFCLCase`.

    Raises:
        FileNotFoundError: When the scenario question file is missing.
    """
    if scenario not in _SCENARIOS:
        raise ValueError(f"unknown BFCL scenario: {scenario}")
    q_path = dataset_dir / f"BFCL_v3_{scenario}.json"
    if not q_path.exists():
        raise FileNotFoundError(f"BFCL file not found: {q_path}")

    gold_by_id: dict[str, list[dict[str, Any]]] = {}
    gold_path = dataset_dir / "possible_answer" / f"BFCL_v3_{scenario}.json"
    if gold_path.exists():
        for line in gold_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                rec = json.loads(line)
                gold_by_id[rec["id"]] = rec.get("ground_truth", [])

    cases: list[BFCLCase] = []
    for line in q_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        rec = json.loads(line)
        functions = rec.get("function", [])
        degraded: list[str] = []
        for func in functions:
            _, deg = function_to_schema(func)
            degraded.extend(deg)
        cases.append(
            BFCLCase(
                case_id=rec["id"],
                scenario=scenario,
                question=_flatten_question(rec.get("question", "")),
                functions=functions,
                ground_truth=gold_by_id.get(rec["id"], []),
                degraded_params=degraded,
            )
        )
    return cases


# --- AST-level checker ----------------------------------------------------


def _values_equivalent(actual: Any, allowed: list[Any]) -> bool:
    """Whether ``actual`` matches any allowed gold value (type-coercing)."""
    for gold in allowed:
        if actual == gold:
            return True
        # Coerce to string for tolerant comparison (numbers/enums as strings).
        if str(actual).strip().lower() == str(gold).strip().lower():
            return True
        # Numeric equivalence (e.g. 10 vs 10.0 vs "10").
        try:
            if float(actual) == float(gold):
                return True
        except (TypeError, ValueError):
            pass
    return False


def _match_single_call(
    call: dict[str, Any], gold_entry: dict[str, Any]
) -> bool:
    """Whether one tool call satisfies one gold ``{func: {param: [values]}}``."""
    gold_func = next(iter(gold_entry))
    if _sanitize_name(gold_func) != _sanitize_name(call.get("name", "")):
        return False
    gold_params = gold_entry[gold_func]
    args = call.get("args", {}) or {}
    for pname, allowed in gold_params.items():
        # An empty-string option means the parameter is optional.
        optional = "" in allowed or None in allowed
        if pname not in args:
            if optional:
                continue
            return False
        if not _values_equivalent(args[pname], allowed):
            return False
    return True


def check_tool_calls(
    calls: list[dict[str, Any]], case: BFCLCase
) -> dict[str, Any]:
    """AST-check model tool calls against a BFCL case.

    Args:
        calls: The model's tool calls (``{name, args}`` dicts).
        case: The BFCL case with gold answers.

    Returns:
        A dict with ``correct`` (bool), ``made_call`` (bool), and a short
        ``reason``. For the irrelevance scenario ``correct`` means *no* call was
        made (false-call detection).
    """
    made_call = bool(calls)
    if not case.expects_call:
        return {
            "correct": not made_call,
            "made_call": made_call,
            "reason": "no call expected" if not made_call else "spurious call",
        }

    gold = case.ground_truth
    if not gold:
        return {"correct": False, "made_call": made_call, "reason": "no gold"}

    if len(calls) != len(gold):
        # BFCL AST checks count calls exactly: an extra call is a failure even
        # when every gold entry is matched.
        return {
            "correct": False,
            "made_call": made_call,
            "reason": f"call count mismatch ({len(calls)} != {len(gold)})",
        }

    # Order-independent bipartite-ish matching (greedy, sufficient for BFCL).
    remaining = list(calls)
    for gold_entry in gold:
        matched_idx = next(
            (i for i, c in enumerate(remaining) if _match_single_call(c, gold_entry)),
            None,
        )
        if matched_idx is None:
            return {
                "correct": False,
                "made_call": made_call,
                "reason": f"no call matches gold {next(iter(gold_entry))}",
            }
        remaining.pop(matched_idx)
    return {"correct": True, "made_call": made_call, "reason": "ok"}
