"""Agent state schemas with DeltaChannel-based incremental checkpointing.

The ``messages`` channel uses LangGraph's ``DeltaChannel`` (aligned with
deepagents ``DeepAgentState``): each checkpoint step stores only the delta
writes instead of snapshotting the full message list, reducing checkpoint
growth from O(N²) to O(N). A full snapshot is taken every 50 steps to bound
replay depth.
"""

from typing import Annotated, Any, Required, cast

from langchain.agents import AgentState
from langchain_core.messages import (
    AnyMessage,
    BaseMessage,
    RemoveMessage,
    convert_to_messages,
)
from langgraph.channels.delta import DeltaChannel  # type: ignore[import-not-found]
from langgraph.graph.message import REMOVE_ALL_MESSAGES

from mini_opencode.tools.todo import TodoItem

from .types import (
    CoordinationState,
    ParentTask,
    SubTask,
    WorkerResult,
)


def _messages_delta_reducer(
    state: list[AnyMessage] | None, writes: list[list[AnyMessage]]
) -> list[AnyMessage]:
    """Batch reducer for the ``messages`` DeltaChannel.

    Adapted from deepagents ``_messages_reducer.py``. Dedups by message ID,
    tombstones via ``RemoveMessage``, resets on ``REMOVE_ALL_MESSAGES``. IDs
    are pre-assigned by LangGraph's ``ensure_message_ids`` hook; id=None
    messages are appended as-is. Raw dict/str/tuple inputs are coerced to
    typed ``BaseMessage``.
    """
    flat: list[Any] = []
    for w in writes:
        if isinstance(w, list):
            flat.extend(w)
        else:
            flat.append(w)
    # Steady state: the reducer's own output is already typed BaseMessages,
    # so the fast path skips convert_to_messages. `state` is None on
    # DeltaChannel.replay_writes for threads whose earliest checkpoint did
    # not seed `messages: []`.
    if state and isinstance(state[0], BaseMessage):
        state_msgs = state
    else:
        state_msgs = cast("list[AnyMessage]", convert_to_messages(state or []))
    msgs = cast("list[AnyMessage]", convert_to_messages(flat))

    # REMOVE_ALL_MESSAGES resets everything; find the last sentinel and
    # discard all state plus all writes before it.
    remove_all_idx = None
    for idx, m in enumerate(msgs):
        if isinstance(m, RemoveMessage) and m.id == REMOVE_ALL_MESSAGES:
            remove_all_idx = idx
    if remove_all_idx is not None:
        state_msgs = []
        msgs = msgs[remove_all_idx + 1 :]

    result: list[AnyMessage | None] = []
    index: dict[str, int] = {}
    for m in state_msgs:
        if m.id is not None:
            index[m.id] = len(result)
        result.append(m)
    for msg in msgs:
        mid = msg.id
        if mid is None:
            result.append(msg)
        elif isinstance(msg, RemoveMessage):
            if mid in index:
                result[index[mid]] = None
                del index[mid]
        elif mid in index:
            result[index[mid]] = msg
        else:
            index[mid] = len(result)
            result.append(msg)
    return [m for m in result if m is not None]


class CodingAgentState(AgentState[Any]):
    """State for the coding agent with memory support.

    ``messages`` uses ``DeltaChannel`` for incremental checkpointing
    (snapshot every 50 steps), aligned with deepagents ``DeepAgentState``.

    Attributes:
        todos: List of todo items for task tracking.
        memory_context: Context from long-term memory to enhance responses.
        user_id: Unique identifier for the user.
        plan: Serialized structured plan (see planning.Plan.to_dict), or None.
    """

    messages: Required[  # type: ignore[misc]
        Annotated[list[AnyMessage], DeltaChannel(_messages_delta_reducer, snapshot_frequency=50)]
    ]
    todos: list[TodoItem]
    memory_context: str
    user_id: str
    plan: dict[str, Any] | None


class MultiAgentState(CodingAgentState):
    """State for multi-agent collaboration.

    Extends CodingAgentState with multi-agent coordination fields
    for the Supervisor-Worker (subagents) pattern.

    Attributes:
        parent_task: The parent task from user request.
        subtasks: List of sub-tasks for workers.
        worker_results: Results from worker executions.
        coordination: Coordination state for workflow management.
        active_workers: Set of currently active worker IDs.
        shared_context: Shared context data accessible by all agents.
    """

    # Multi-agent specific fields
    parent_task: ParentTask | None
    subtasks: list[SubTask]
    worker_results: dict[str, WorkerResult]
    coordination: CoordinationState
    active_workers: set[str]
    shared_context: dict[str, Any]

    @classmethod  # type: ignore[misc]
    def create_initial(
        cls,
        user_id: str = "default",
        memory_context: str = "",
    ) -> dict[str, Any]:
        """Create initial state for a new multi-agent session.

        Args:
            user_id: The user identifier.
            memory_context: Initial memory context.

        Returns:
            Initial state dictionary.
        """
        return {
            "messages": [],
            "todos": [],
            "memory_context": memory_context,
            "user_id": user_id,
            "parent_task": None,
            "subtasks": [],
            "worker_results": {},
            "coordination": CoordinationState(),
            "active_workers": set(),
            "shared_context": {},
        }
