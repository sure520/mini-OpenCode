"""SubagentsWorkflowRunner — high-level runner for the subagents workflow.

Provides blocking execution (run), streaming execution (stream_run),
and HITL resume (resume_run) for the Supervisor-Worker workflow.
"""

from typing import Any

import structlog
from langchain_core.messages import HumanMessage

from mini_opencode.agents.types import CoordinationState

from .builder import MAX_FIX_ITERATIONS
from .supervisor import build_subagents_workflow

logger = structlog.get_logger()


class SubagentsWorkflowRunner:
    """Runner for executing the Subagents workflow.

    Provides a high-level interface for running the Supervisor-Worker
    subagents workflow. The supervisor dynamically decides which
    subagent to call, what input to provide, and when to stop.

    Supports both blocking execution (``run``) and streaming execution
    (``stream_run``) for real-time TUI progress updates.

    Attributes:
        workflow: The compiled supervisor workflow.
        pattern: The tool pattern being used.
        max_iterations: Maximum fix-test cycles (informational hint).
    """

    def __init__(
        self,
        model: Any = None,
        pattern: str = "tool_per_agent",
        max_iterations: int = MAX_FIX_ITERATIONS,
        checkpointer: Any | None = None,
    ):
        """Initialize the Subagents workflow runner.

        Args:
            model: Language model. If None, uses default.
            pattern: Tool pattern ("tool_per_agent" or "single_dispatch").
            max_iterations: Maximum fix-test cycles (informational).
            checkpointer: LangGraph checkpointer for state persistence.
        """
        self.workflow = build_subagents_workflow(
            model=model, pattern=pattern, checkpointer=checkpointer,
        )
        self.pattern = pattern
        self.max_iterations = max_iterations
        self._checkpointer = checkpointer
        self._logger = logger.bind(runner="SubagentsWorkflowRunner")

    def _build_initial_state(
        self,
        user_request: str,
        user_id: str = "default",
        memory_context: str = "",
    ) -> dict[str, Any]:
        """Build the initial state for a workflow invocation.

        Args:
            user_request: The user's coding request.
            user_id: User identifier for memory isolation.
            memory_context: Context from long-term memory.

        Returns:
            Initial state dictionary compatible with SubagentsState.
        """
        message_content = user_request
        if memory_context:
            message_content = (
                f"## Memory Context\n{memory_context}\n\n"
                f"## User Request\n{user_request}"
            )

        return {
            "messages": [HumanMessage(content=message_content)],
            "todos": [],
            "memory_context": memory_context,
            "user_id": user_id,
            "parent_task": None,
            "subtasks": [],
            "worker_results": {},
            "coordination": CoordinationState(),
            "active_workers": set(),
            "shared_context": {},
            "subagent_history": [],
            "iteration_count": 0,
        }

    async def run(
        self,
        user_request: str,
        user_id: str = "default",
        memory_context: str = "",
        config: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Run the Subagents workflow for a user request (blocking).

        Args:
            user_request: The user's coding request.
            user_id: User identifier for memory isolation.
            memory_context: Context from long-term memory.
            config: Additional LangGraph configuration.

        Returns:
            Final workflow state with results.
        """
        self._logger.info(
            "workflow_started",
            user_id=user_id,
            request_length=len(user_request),
            pattern=self.pattern,
        )

        initial_state = self._build_initial_state(
            user_request, user_id, memory_context,
        )

        try:
            final_state = await self.workflow.ainvoke(
                initial_state,
                config=config or {},
            )
            self._logger.info("workflow_completed")
            return final_state
        except Exception as e:
            self._logger.error("workflow_failed", error=str(e))
            raise

    async def stream_run(
        self,
        user_request: str,
        user_id: str = "default",
        memory_context: str = "",
        config: dict[str, Any] | None = None,
    ) -> Any:
        """Stream the Subagents workflow, yielding events.

        Yields tuples of ``(event_type, chunk)`` where:
        - ``("messages", (AIMessageChunk, metadata))`` — streaming tokens.
        - ``("updates", {node_name: node_output})`` — node completions.

        Yields:
            Async generator of ``(event_type, chunk)`` tuples.
        """
        from langgraph.errors import GraphInterrupt

        self._logger.info(
            "workflow_stream_started",
            user_id=user_id,
            request_length=len(user_request),
            pattern=self.pattern,
        )

        initial_state = self._build_initial_state(
            user_request, user_id, memory_context,
        )

        _interrupt_in_stream = False

        try:
            async for event_type, chunk in self.workflow.astream(
                initial_state,
                stream_mode=["messages", "updates"],
                config=config or {},
            ):
                if event_type == "updates" and isinstance(chunk, dict) and "__interrupt__" in chunk:
                    _interrupt_in_stream = True
                yield (event_type, chunk)
        except GraphInterrupt as e:
            if not _interrupt_in_stream:
                self._logger.info(
                    "hitl_interrupt_captured", interrupt_count=len(e.interrupts),
                )
                yield ("updates", {"__interrupt__": e.interrupts})

        self._logger.info("workflow_stream_completed")

    async def resume_run(
        self,
        thread_id: str,
        user_answer: str,
        config: dict[str, Any] | None = None,
    ) -> Any:
        """Resume the workflow after a HITL interrupt.

        Args:
            thread_id: The thread_id used in the original stream_run.
            user_answer: The user's response to the HITL question.
            config: Additional LangGraph configuration.

        Yields:
            Async generator of ``(event_type, chunk)`` tuples.
        """
        from langgraph.types import Command
        from langgraph.errors import GraphInterrupt

        self._logger.info(
            "workflow_resume_started",
            thread_id=thread_id,
            answer_length=len(str(user_answer)),
        )

        resume_config = {
            "configurable": {"thread_id": thread_id},
            **(config or {}),
        }

        _interrupt_in_stream = False

        try:
            async for event_type, chunk in self.workflow.astream(
                Command(resume=user_answer),
                config=resume_config,
                stream_mode=["messages", "updates"],
            ):
                if event_type == "updates" and isinstance(chunk, dict) and "__interrupt__" in chunk:
                    _interrupt_in_stream = True
                yield (event_type, chunk)
        except GraphInterrupt as e:
            if not _interrupt_in_stream:
                self._logger.info(
                    "hitl_interrupt_captured_resume",
                    interrupt_count=len(e.interrupts),
                )
                yield ("updates", {"__interrupt__": e.interrupts})

        self._logger.info("workflow_resume_completed")

    def get_result(self, state: dict[str, Any]) -> str:
        """Extract the final response from workflow state.

        Args:
            state: The final workflow state.

        Returns:
            The supervisor's final response string.
        """
        messages = state.get("messages", [])
        if messages:
            for msg in reversed(messages):
                if hasattr(msg, "type") and msg.type == "ai":
                    return str(msg.content)
                elif isinstance(msg, dict) and msg.get("type") == "ai":
                    return str(msg.get("content", ""))
        return "工作流执行完成，但未生成最终响应。"

    def get_summary(self, state: dict[str, Any]) -> dict[str, Any]:
        """Get a summary of the workflow execution.

        Args:
            state: The final workflow state.

        Returns:
            Summary dict with statistics.
        """
        messages = state.get("messages", [])
        tool_call_count = 0
        for msg in messages:
            if hasattr(msg, "type") and msg.type == "tool":
                tool_call_count += 1

        return {
            "total_messages": len(messages),
            "subagent_calls": tool_call_count,
            "pattern": self.pattern,
            "subagent_history": state.get("subagent_history", []),
            "iteration_count": state.get("iteration_count", 0),
        }
