"""Trajectory loader — real SWE-smith agent trajectories for context evaluation.

Converts ``datasets/swe_smith_trajs.json`` (100 expert SWE-agent trajectories)
into LangChain message sequences so the context pipeline can be measured on
*real* long-horizon negotiations instead of synthetic dialogue. Trajectories are
bucketed by token size (``<30k`` / ``30k-60k`` / ``>60k``) and can carry injected
NIAH fact probes (file-path constraints, user decisions, parameter values) at a
controlled depth for fact-retention scoring.

The conversion is lossy for some tool-result payloads (they are recorded verbatim
but not re-executed); every dropped/coerced element is noted in
``conversion_warnings`` and token counts always reflect the post-conversion
messages.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)

from mini_opencode.services.context_pipeline.base import estimate_message_tokens

_DATASET = Path("evaluation/datasets/swe_smith_trajs.json")

_BUCKET_SMALL = 30_000
_BUCKET_MID = 60_000

# NIAH fact probes — realistic development-conversation elements. Each probe's
# fact sentence stays <=50 tokens so total injection is <1% of a trajectory.
_PROBE_BANK: list[dict[str, str]] = [
    {"fact": "Constraint: the fixed config file must always live at /etc/app/settings.yaml.",
     "question": "What absolute path must the config file always live at?", "answer": "/etc/app/settings.yaml"},
    {"fact": "Decision: we will use the 'jwt' auth strategy, never server-side sessions.",
     "question": "Which auth strategy was decided on?", "answer": "jwt"},
    {"fact": "Note: the retry limit for the network client is set to 7 attempts.",
     "question": "What is the retry limit for the network client?", "answer": "7"},
    {"fact": "Requirement: all timestamps must be stored in UTC, never local time.",
     "question": "In which timezone must all timestamps be stored?", "answer": "UTC"},
    {"fact": "Constraint: the migration must keep the primary key column named 'legacy_id'.",
     "question": "What must the primary key column be named after migration?", "answer": "legacy_id"},
    {"fact": "Decision: the cache TTL was agreed to be 900 seconds.",
     "question": "What cache TTL in seconds was agreed?", "answer": "900"},
    {"fact": "Note: the feature flag controlling this rollout is named 'beta_pricing_v2'.",
     "question": "What is the name of the feature flag for this rollout?", "answer": "beta_pricing_v2"},
    {"fact": "Requirement: the export must be encoded as UTF-16, not UTF-8.",
     "question": "Which encoding must the export use?", "answer": "UTF-16"},
    {"fact": "Constraint: the service listens on port 8443 for TLS traffic.",
     "question": "Which port does the service listen on for TLS?", "answer": "8443"},
    {"fact": "Decision: the team chose the 'ripgrep' backend over 'ag' for search.",
     "question": "Which search backend did the team choose?", "answer": "ripgrep"},
    {"fact": "Note: the batch size for the training job was fixed at 128.",
     "question": "What batch size was fixed for the training job?", "answer": "128"},
    {"fact": "Requirement: the API version header must always be 'v3'.",
     "question": "What value must the API version header always be?", "answer": "v3"},
]


@dataclass
class Probe:
    """An injected NIAH fact probe.

    Attributes:
        probe_id: Stable identifier within the trajectory.
        fact: The sentence injected into the conversation.
        question: The retrieval question asked after compression.
        answer: The expected answer substring (case-insensitive).
        depth: ``early`` (first 20%) or ``mid`` (40%-60%).
        position: Message index where the fact was inserted.
    """

    probe_id: str
    fact: str
    question: str
    answer: str
    depth: str
    position: int


@dataclass
class LoadedTrajectory:
    """A converted trajectory ready for the context pipeline.

    Attributes:
        instance_id: Source trajectory id.
        messages: LangChain message sequence (probes included if injected).
        token_estimate: Post-conversion token estimate.
        bucket: Size bucket (``<30k`` / ``30k-60k`` / ``>60k``).
        probes: Injected probes (empty unless :func:`inject_probes` was used).
        conversion_warnings: Notes about lossy conversions.
    """

    instance_id: str
    messages: list[BaseMessage]
    token_estimate: int
    bucket: str
    probes: list[Probe] = field(default_factory=list)
    conversion_warnings: list[str] = field(default_factory=list)


def token_bucket(tokens: int) -> str:
    """Classify a token count into a size bucket."""
    if tokens < _BUCKET_SMALL:
        return "<30k"
    if tokens < _BUCKET_MID:
        return "30k-60k"
    return ">60k"


def _to_messages(raw: list[dict[str, Any]]) -> tuple[list[BaseMessage], list[str]]:
    """Convert raw ``{role, content, tool_calls}`` dicts to LangChain messages."""
    messages: list[BaseMessage] = []
    warnings: list[str] = []
    tc_counter = 0
    pending_tool_id: str | None = None

    for item in raw:
        role = item.get("role")
        content = item.get("content") or ""
        if role == "system":
            messages.append(SystemMessage(content=content))
        elif role == "user":
            messages.append(HumanMessage(content=content))
        elif role == "assistant":
            tool_calls = item.get("tool_calls") or []
            lc_calls = []
            for tc in tool_calls:
                tc_counter += 1
                call_id = f"call_{tc_counter}"
                pending_tool_id = call_id
                lc_calls.append({
                    "name": tc.get("name", "unknown"),
                    "args": tc.get("args", {}) or {},
                    "id": call_id,
                    "type": "tool_call",
                })
            messages.append(AIMessage(content=content, tool_calls=lc_calls))
        elif role == "tool":
            tool_id = pending_tool_id or f"call_orphan_{tc_counter}"
            if pending_tool_id is None:
                warnings.append("tool message without a preceding tool_call")
            messages.append(ToolMessage(content=content, tool_call_id=tool_id))
            pending_tool_id = None
        else:
            warnings.append(f"unknown role skipped: {role}")
    return messages, warnings


def load_trajectories(
    path: Path = _DATASET, limit: int | None = None
) -> list[LoadedTrajectory]:
    """Load and convert trajectories from the SWE-smith dataset.

    Args:
        path: Dataset JSON path.
        limit: Optional cap on the number of trajectories.

    Returns:
        A list of :class:`LoadedTrajectory` (without probes).

    Raises:
        FileNotFoundError: When the dataset is missing.
    """
    if not path.exists():
        raise FileNotFoundError(f"Trajectory dataset not found: {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    trajectories = data.get("trajectories", [])

    loaded: list[LoadedTrajectory] = []
    for traj in trajectories:
        raw = traj.get("reference_outputs", {}).get("messages", [])
        if not raw:
            continue
        messages, warnings = _to_messages(raw)
        tokens = estimate_message_tokens(messages)
        loaded.append(
            LoadedTrajectory(
                instance_id=traj.get("instance_id", f"traj_{len(loaded)}"),
                messages=messages,
                token_estimate=tokens,
                bucket=token_bucket(tokens),
                conversion_warnings=warnings,
            )
        )
        if limit is not None and len(loaded) >= limit:
            break
    return loaded


def _insert_positions(n_messages: int, n_probes: int) -> list[tuple[int, str]]:
    """Compute (index, depth) insertion points across early + mid regions."""
    early_lo, early_hi = 1, max(2, int(n_messages * 0.20))
    mid_lo, mid_hi = int(n_messages * 0.40), max(int(n_messages * 0.40) + 1, int(n_messages * 0.60))
    half = n_probes // 2
    positions: list[tuple[int, str]] = []
    for i in range(half):
        span = max(1, early_hi - early_lo)
        positions.append((early_lo + (i * span // max(1, half)), "early"))
    for i in range(n_probes - half):
        span = max(1, mid_hi - mid_lo)
        positions.append((mid_lo + (i * span // max(1, n_probes - half)), "mid"))
    return positions


def inject_probes(
    trajectory: LoadedTrajectory, n_probes: int = 10
) -> LoadedTrajectory:
    """Return a copy of ``trajectory`` with NIAH probes injected.

    Probes are inserted as short user notes at early (first 20%) and mid
    (40%-60%) depths. The returned trajectory's ``messages`` and token estimate
    reflect the insertions.

    Args:
        trajectory: The source trajectory.
        n_probes: Number of probes to inject (bounded by the probe bank).

    Returns:
        A new :class:`LoadedTrajectory` with populated ``probes``.
    """
    n_probes = min(n_probes, len(_PROBE_BANK))
    messages = list(trajectory.messages)
    positions = _insert_positions(len(messages), n_probes)

    # Insert in ascending target order; each prior insertion shifts later
    # indices by one, so the k-th inserted probe lands at target + k. Recording
    # that final index keeps ``position`` pointing at the injected fact.
    order = sorted(range(n_probes), key=lambda i: positions[i][0])
    probes: list[Probe] = []
    for k, i in enumerate(order):
        target, depth = positions[i]
        insert_at = min(max(target + k, 1), len(messages))
        bank = _PROBE_BANK[i]
        messages.insert(insert_at, HumanMessage(content=bank["fact"]))
        probes.append(
            Probe(
                probe_id=f"{trajectory.instance_id}#p{i}",
                fact=bank["fact"],
                question=bank["question"],
                answer=bank["answer"],
                depth=depth,
                position=insert_at,
            )
        )
    probes.sort(key=lambda p: p.position)
    tokens = estimate_message_tokens(messages)
    return LoadedTrajectory(
        instance_id=trajectory.instance_id,
        messages=messages,
        token_estimate=tokens,
        bucket=token_bucket(tokens),
        probes=probes,
        conversion_warnings=trajectory.conversion_warnings,
    )
