"""Controller for managing the AI agent and its interactions.

Supports three modes:
- "single": Traditional single-agent mode using create_coding_agent + astream.
- "workflow": Multi-agent DAG workflow (Plan-Code-Test-Fix).
- "subagents": Supervisor-Worker dynamic orchestration.

All message output is routed through ToadConversation's block system.
"""

import asyncio
import datetime
import re
import traceback
from pathlib import Path
from typing import Any, AsyncIterator

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import (
    AIMessage,
    AIMessageChunk,
    AnyMessage,
    HumanMessage,
    ToolMessage,
)
from textual.app import App

from mini_opencode import project
from mini_opencode.agents import create_coding_agent
from mini_opencode.agents.middleware.message_validation import fix_incomplete_tool_calls
from mini_opencode.agents.state import MultiAgentState
from mini_opencode.agents.subagents_workflow import SubagentsWorkflowRunner
from mini_opencode.agents.types import CoordinationState, TaskStatus
from mini_opencode.agents.workflow import CodingWorkflowRunner, compile_coding_workflow
from mini_opencode.cli.components.toad import (
    PlanView,
    QuestionCard,
    ToadConversation,
)
from mini_opencode.cli.components.workflow import WorkflowView
from mini_opencode.cli.components.toad.toad_block import (
    AgentResponseBlock,
    ToolCallBlock,
)
from mini_opencode.config import (
    get_config_section,
    set_active_chat_model,
    set_agent_mode,
)
from mini_opencode.config.memory_config import (
    get_tiered_memory_config,
    get_tiered_memory_enabled,
)
from mini_opencode.logging_config import get_agent_logger
from mini_opencode.models.ids import SessionId, generate_task_id
from mini_opencode.services import MemoryService
from mini_opencode.services.session_manager import SessionManager
from mini_opencode.services.memory.tiered_memory import TieredMemoryManager
from mini_opencode.services.multimodal import get_multimodal_processor
from mini_opencode.tools.mcp.mcp_manager import get_mcp_manager
from mini_opencode.tools.sandbox.manager import SandboxManager, get_sandbox_manager


class AgentController:
    """Controller for managing the AI agent and its interactions.

    Routes all output through ToadConversation's block system
    instead of the old scattered ChatView / TerminalView / EditorTabs.
    """

    def __init__(self, app: 'App[Any]'):
        self.app = app
        self._coding_agent = None
        self._mcp_tools: list[Any] = []
        self._terminal_tool_calls: list[str] = []
        self._file_modification_tool_calls: dict[str, str] = {}
        self._session = SessionManager(project.root_dir)
        self._cancelled = False
        self._mcp_manager = get_mcp_manager()
        self._config_watch_enabled = False
        self._log = get_agent_logger()

        # Memory: dual-track (flat MemoryService or TieredMemoryManager)
        self._memory_service: MemoryService | None = None
        self._tiered_memory: TieredMemoryManager | None = None

        # Sandbox
        self._sandbox_manager: SandboxManager | None = None

        # Workflow mode
        self._mode: str = "single"  # "single" | "workflow" | "subagents"
        self._workflow_runner: CodingWorkflowRunner | None = None
        self._subagents_runner: SubagentsWorkflowRunner | None = None

        self._current_user_message: HumanMessage | None = None
        self._current_ai_message: AIMessage | None = None

        # Multi-modal processor
        self._multimodal_processor = get_multimodal_processor()

    @property
    def is_generating(self) -> bool:
        """Check if the agent is currently generating."""
        if hasattr(self.app, "is_generating"):
            return bool(self.app.is_generating)
        return False

    @is_generating.setter
    def is_generating(self, value: bool) -> None:
        """Set the generating state on the app."""
        if hasattr(self.app, "is_generating"):
            self.app.is_generating = value

    # ==================== Conversation Helper ====================

    def _conv(self) -> ToadConversation:
        """Get the ToadConversation widget from the app."""
        return self.app.query_one("#toad-conversation", ToadConversation)

    # ==================== Init ====================

    async def init_agent(self, enable_config_watch: bool = True) -> None:
        """Initialize the agent, memory, sandbox, and workflow mode."""
        conv = self._conv()

        # --- Initialize session (checkpointer + session ID resolution) ---
        auto_resume_cfg = get_config_section(['session', 'auto_resume'])
        if auto_resume_cfg is None:
            auto_resume_cfg = True
        await self._session.init(auto_resume=auto_resume_cfg)
        self._log.info("agent_initializing",
                       session_id=self._session.session_id,
                       is_resuming=self._session.is_resuming)

        # --- Load MCP tools ---
        try:
            self._mcp_tools = await self._mcp_manager.load_tools()
            tool_count = len(self._mcp_tools)
        except Exception:
            tool_count = 0

        self._mcp_manager.on_tools_updated(self._on_tools_updated)
        self._log.info("mcp_tools_loaded", tool_count=tool_count)

        if enable_config_watch:
            await self.start_config_watch()

        # --- Initialize memory (tiered or flat) ---
        memory_enabled = get_config_section(['memory', 'enabled'])
        memory_enabled = memory_enabled if isinstance(memory_enabled, bool) else True
        memory_user_id = get_config_section(['memory', 'user_id'])
        memory_user_id = (
            memory_user_id if isinstance(memory_user_id, str) else 'default'
        )

        tiered_enabled = get_tiered_memory_enabled()
        if tiered_enabled and memory_enabled:
            try:
                tiered_config = get_tiered_memory_config()
                self._tiered_memory = TieredMemoryManager(
                    config=tiered_config,
                    user_id=memory_user_id,
                    mem0_enabled=memory_enabled,
                )
                self._tiered_memory.short_term.set_session(self._session.session_id)
                self._log.info("tiered_memory_initialized", user_id=memory_user_id)
            except Exception as e:
                self._tiered_memory = None
                self._log.warning("tiered_memory_init_failed", error=str(e))

        # Fallback to flat MemoryService if tiered is not active
        if self._tiered_memory is None:
            self._memory_service = MemoryService(
                enabled=memory_enabled, user_id=memory_user_id
            )
            self._log.info("flat_memory_initialized", user_id=memory_user_id, enabled=memory_enabled)

        # --- Initialize sandbox ---
        sandbox_enabled = get_config_section(['sandbox', 'enabled'])
        sandbox_enabled = sandbox_enabled if isinstance(sandbox_enabled, bool) else False
        if sandbox_enabled:
            try:
                self._sandbox_manager = get_sandbox_manager(
                    project_root=str(project.root_dir)
                )
                self._log.info("sandbox_initialized")
            except Exception as e:
                self._sandbox_manager = None
                self._log.warning("sandbox_init_failed", error=str(e))

        # --- Initialize workflow mode ---
        workflow_enabled = get_config_section(['workflow', 'enabled'])
        workflow_enabled = (
            workflow_enabled if isinstance(workflow_enabled, bool) else False
        )
        if workflow_enabled:
            default_mode = get_config_section(['workflow', 'default_mode'])
            self._mode = (
                default_mode
                if isinstance(default_mode, str)
                and default_mode in ("single", "workflow", "subagents")
                else "single"
            )
            max_iter = get_config_section(['workflow', 'max_fix_iterations'])
            max_iter = max_iter if isinstance(max_iter, int) else 3
            self._workflow_runner = CodingWorkflowRunner(max_iterations=max_iter)
            if self._mode == "subagents":
                try:
                    self._subagents_runner = SubagentsWorkflowRunner(
                        max_iterations=max_iter,
                        checkpointer=self._session.checkpointer,
                    )
                except Exception:
                    self._mode = "single"
                    self._subagents_runner = None

        # --- Load single-agent (always needed for single mode and session resume) ---
        try:
            self._coding_agent = create_coding_agent(
                plugin_tools=self._mcp_tools,
                checkpointer=self._session.checkpointer,
                memory_service=self._memory_service,
                tiered_memory=self._tiered_memory,
                agent_mode="coding",
            )
        except Exception as e:
            self._log.error("agent_load_failed", error=str(e))
            conv.add_agent_response(f"Error loading agent: {e}")
            await asyncio.sleep(3)
            self.app.exit(1)
            return

        # --- Auto-resume: restore previous session if resuming ---
        if self._session.is_resuming:
            messages = await self._session.load_messages(self._coding_agent)
            if messages:
                self._restore_ui_from_messages(messages)
                mem_status = "on" if (self._tiered_memory or (self._memory_service and self._memory_service.is_enabled)) else "off"
                conv.add_agent_response(
                    f"**Session restored.** {len(messages)} messages | "
                    f"{tool_count} tools | memory {mem_status} | mode `{self._mode}`"
                )
                self.is_generating = False
                if hasattr(self.app, 'focus_input'):
                    self.app.focus_input()
                self._log.info("agent_initialized", mode=self._mode, tools=tool_count,
                              memory=mem_status, resumed=True, messages=len(messages))
                return
            # No messages found — start fresh with a new session
            self._session.start_new_session()
            self._tiered_memory.short_term.set_session(self._session.session_id) if self._tiered_memory else None

        # Show a single clean welcome line
        mem_status = "on" if (self._tiered_memory or (self._memory_service and self._memory_service.is_enabled)) else "off"
        conv.add_agent_response(
            f"**mini-OpenCode ready.** {tool_count} tools | memory {mem_status} | mode `{self._mode}`"
        )
        self.is_generating = False
        if hasattr(self.app, 'focus_input'):
            self.app.focus_input()
        self._log.info("agent_initialized", mode=self._mode, tools=tool_count, memory=mem_status)

    # ==================== User Input Handling ====================

    async def handle_user_input(
        self,
        user_message: HumanMessage,
        model: BaseChatModel | None = None,
    ) -> None:
        """Handle user input - dispatches to single-agent or workflow mode.

        Args:
            user_message: The user's message.
            model: Optional model to use for this request (overrides default).
        """
        self._cancelled = False
        self._current_user_message = user_message
        self._current_ai_message = None

        # Store the model override for this request
        self._request_model = model

        # Sanitize checkpoint: fix any incomplete tool_call sequences
        # left over from a previous cancelled session.
        await self._sanitize_checkpoint()

        content_preview = str(user_message.content)[:200] if user_message.content else "(empty)"
        self._log.info("user_input_received", mode=self._mode, content_preview=content_preview)

        try:
            await asyncio.sleep(0)
            self.is_generating = True
            if self._mode == "workflow" and self._workflow_runner:
                await self._handle_workflow_input(user_message)
            elif self._mode == "subagents":
                await self._handle_subagents_input(user_message)
            else:
                await self._handle_single_agent_input(user_message)
        except asyncio.CancelledError:
            self._cancelled = True
            self._log.warning("agent_cancelled")
        except Exception as e:
            if not self._cancelled:
                conv = self._conv()
                tb = traceback.format_exc()
                # Show a user-friendly error with a short traceback hint
                short_tb = tb.splitlines()[-2:] if tb else []
                conv.add_agent_response(
                    f"An error occurred: {e}\n"
                    + ("\n".join(short_tb) if short_tb else "")
                    + "\nPlease try again."
                )
                self._log.error("agent_error", error=str(e), traceback=traceback.format_exc())
        finally:
            self.is_generating = False
            if not self._cancelled:
                await self.save_current_history()
            conv = self._conv()
            await conv.finalize_agent_response()
            conv.focus_prompt()
            self._log.info("agent_turn_completed", cancelled=self._cancelled)

    async def _handle_single_agent_input(self, user_message: HumanMessage) -> None:
        """Handle input in single-agent mode (existing astream logic).

        LangGraph ``stream_mode=["messages", "updates"]`` fires BOTH
        streaming chunks (``messages``) and complete node outputs
        (``updates``).  To avoid showing the same AI text twice we
        track ``_streaming_ai_shown``: when the streaming phase has
        already rendered the content, the ``updates`` phase only
        processes tool-calls (which are NOT present in chunks).
        """
        if not self._coding_agent:
            self._conv().add_agent_response(
                "Agent not initialized. Please restart the application."
            )
            return

        conv = self._conv()
        current_ai_message: AIMessageChunk | None = None
        agent_block: AgentResponseBlock | None = None
        # Track whether we already displayed AI content via streaming.
        # If True, the ``updates`` handler will NOT create another block.
        streaming_ai_shown: bool = False
        stream_start = datetime.datetime.now()
        self._log.info("llm_stream_started")

        # Dynamic model override: temporarily swap the agent's model
        # if a request-specific model was provided (e.g., for multimodal).
        original_model = None
        request_model = getattr(self, '_request_model', None)
        if request_model is not None:
            original_model = self._coding_agent.model
            self._coding_agent.model = request_model
            model_name = (
                getattr(request_model, 'model_name', None)
                or getattr(request_model, 'model', None)
                or str(type(request_model).__name__)
            )
            self._log.info("model_overridden", model=str(model_name))

        try:
            async for event_type, chunk in self._coding_agent.astream(
                {"messages": [user_message]},
                stream_mode=["messages", "updates"],
                config={"recursion_limit": 200, **self._session.session.config},
            ):
                if self._cancelled:
                    break

                await asyncio.sleep(0)

                if event_type == "messages":
                    message_chunk, _ = chunk
                    if isinstance(message_chunk, AIMessageChunk):
                        streaming_ai_shown = True
                        # Extract the *incremental* text from this chunk
                        # (not the accumulated text).  MarkdownStream
                        # expects token-by-token input.
                        incremental_text = message_chunk.content or ""
                        if current_ai_message is None:
                            current_ai_message = message_chunk
                            conv.add_agent_response(incremental_text)
                        else:
                            current_ai_message += message_chunk
                            # Send only the incremental chunk to MarkdownStream
                            if incremental_text:
                                await conv.stream_agent_chunk(incremental_text)

                elif event_type == 'updates':
                    current_ai_message = None
                    agent_block = None
                    # NOTE: Do NOT reset streaming_ai_shown here!
                    # It must remain True so the updates handler can
                    # skip the duplicate content.  Reset happens at the
                    # END of this block, after all messages are processed.

                    for role, node_output in chunk.items():
                        if self._cancelled:
                            break
                        if node_output is None:
                            continue
                        self._log.info("node_completed", node=role)
                        messages: list[AnyMessage] = node_output.get('messages', []) if isinstance(node_output, dict) else []
                        for message in messages:
                            if self._cancelled:
                                break
                            await asyncio.sleep(0)
                            if isinstance(message, AIMessage):
                                self._current_ai_message = message
                                # Only add a new content block if the
                                # streaming phase did NOT already show
                                # this text (e.g. when there were only
                                # tool-calls and no visible content).
                                if message.content and not streaming_ai_shown:
                                    conv.add_agent_response(message.content)
                                    self._log.info(
                                        "ai_response",
                                        content_length=len(message.content),
                                        streamed=False,
                                    )
                                elif streaming_ai_shown:
                                    self._log.info(
                                        "ai_response",
                                        content_length=len(message.content),
                                        streamed=True,
                                    )
                                # Process tool-calls – they are
                                # NOT included in AIMessageChunk stream.
                                if message.tool_calls:
                                    # Converted invalid calls (from middleware)
                                    # are displayed as error blocks, not as
                                    # normal ToolCallBlocks.
                                    converted_ids: list[str] = (
                                        message.additional_kwargs.get(
                                            "_converted_invalid_ids", []
                                        )
                                    )  # type: ignore[assignment]
                                    if converted_ids:
                                        self._process_invalid_tool_calls(
                                            converted_ids, message, conv
                                        )
                                        # Exclude converted ids from normal
                                        # ToolCallBlock processing.
                                        valid_ids = set(converted_ids)
                                        saved_tc = message.tool_calls
                                        message.tool_calls = [
                                            tc for tc in saved_tc
                                            if tc.get("id") not in valid_ids
                                        ]
                                        if message.tool_calls:
                                            self._process_tool_call_message(message)
                                        message.tool_calls = saved_tc
                                    else:
                                        self._process_tool_call_message(message)
                            elif isinstance(message, ToolMessage):
                                self._process_tool_message(message)

                    # NOW reset for the next node
                    streaming_ai_shown = False
        except asyncio.CancelledError:
            self._cancelled = True
            self.is_generating = False
        finally:
            # Restore original model if it was overridden
            if original_model is not None:
                self._coding_agent.model = original_model
                self._log.info("model_restored")

        elapsed = (datetime.datetime.now() - stream_start).total_seconds()
        self._log.info("llm_stream_completed", elapsed_seconds=round(elapsed, 2))

    async def _handle_workflow_input(self, user_message: HumanMessage) -> None:
        """Handle input in workflow mode (Plan-Code-Test-Fix DAG)."""
        conv = self._conv()

        # Get memory context
        memory_context = await self._get_memory_context_async(user_message.content)

        # Add task context to working memory
        if self._tiered_memory:
            self._tiered_memory.add_task_context(
                task_id=generate_task_id(),
                content=user_message.content,
                metadata={'type': 'workflow_request'},
            )

        # Build initial state
        memory_user_id = get_config_section(['memory', 'user_id'])
        memory_user_id = (
            memory_user_id if isinstance(memory_user_id, str) else 'default'
        )
        max_iter = get_config_section(['workflow', 'max_fix_iterations'])
        max_iter = max_iter if isinstance(max_iter, int) else 3

        initial_state = MultiAgentState.create_initial(
            user_id=memory_user_id,
            memory_context=memory_context,
        )
        initial_state["messages"] = [user_message]
        initial_state["coordination"] = CoordinationState(
            max_iterations=max_iter
        )

        # Compile workflow and stream updates
        compiled = compile_coding_workflow()
        conv.add_shell_result("$ Workflow started (Plan-Code-Test-Fix)")

        final_state: dict[str, Any] | None = None

        try:
            async for chunk in compiled.astream(
                initial_state,
                stream_mode="updates",
                config={"recursion_limit": 75},
            ):
                if self._cancelled:
                    break

                await asyncio.sleep(0)

                for node_name, node_output in chunk.items():
                    if self._cancelled:
                        break

                    subtasks = node_output.get("subtasks", [])
                    coordination = node_output.get(
                        "coordination", CoordinationState()
                    )

                    phase = (
                        coordination.phase.value
                        if hasattr(coordination, 'phase')
                        else node_name
                    )

                    # Update plan view in sidebar
                    self._update_plan_from_subtasks(subtasks)

                    conv.add_shell_result(f"  [{node_name}] phase: {phase}")
                    final_state = node_output

        except asyncio.CancelledError:
            self._cancelled = True
            conv.add_shell_result("$ [Workflow cancelled]")
            return

        # Extract and display result
        if final_state and not self._cancelled:
            runner = CodingWorkflowRunner()
            result_text = runner.get_result(final_state)

            conv.add_agent_response(result_text)
        elif not self._cancelled:
            conv.add_agent_response(
                "Workflow completed but no final response was generated."
            )

    async def _handle_subagents_input(self, user_message: HumanMessage) -> None:
        """Handle input in subagents mode (Supervisor-Worker) with HITL support.

        Uses ``stream_mode=["messages", "updates"]`` dual-stream to
        provide both token-by-token AI output and node-completion events.

        Streaming strategy (mirrors ``_handle_single_agent_input``):

        - **messages** events: ``AIMessageChunk`` tokens are rendered
          in real-time via ``MarkdownStream`` so the user sees the
          supervisor's thinking as it happens.
        - **updates** events: Complete node outputs are processed for
          progress display (subagent calls), tool-call extraction,
          and final-state tracking.  The ``streaming_ai_shown`` flag
          prevents duplicate content display.

        HITL flow:
        1. Stream until interrupt is detected in an ``updates`` chunk
        2. Render a ``QuestionCard`` in the TUI
        3. Wait for the user to answer
        4. Resume the workflow with ``Command(resume=answer)``
        5. Continue streaming (supports multi-round questions)
        """
        conv = self._conv()

        if self._subagents_runner is None:
            max_iter = get_config_section(['workflow', 'max_fix_iterations'])
            max_iter = max_iter if isinstance(max_iter, int) else 3
            try:
                self._subagents_runner = SubagentsWorkflowRunner(
                    max_iterations=max_iter,
                    checkpointer=self._session.checkpointer,
                )
            except Exception as e:
                conv.add_agent_response(f"Subagents runner init failed: {e}")
                return

        # Memory context (same pattern as workflow mode).
        memory_context = await self._get_memory_context_async(user_message.content)
        memory_user_id = get_config_section(['memory', 'user_id'])
        memory_user_id = (
            memory_user_id if isinstance(memory_user_id, str) else 'default'
        )
        if self._tiered_memory:
            self._tiered_memory.add_task_context(
                task_id=generate_task_id(),
                content=user_message.content,
                metadata={'type': 'subagents_request'},
            )

        conv.add_shell_result("$ Subagents started (Supervisor-Worker)")

        final_state: dict[str, Any] | None = None
        stream_config = {
            **self._session.session.config,
            "recursion_limit": 75,
        }

        # Use a loop-based approach so that any number of HITL
        # interrupts can be handled (not just 2 levels).
        #
        # Each iteration picks the appropriate async generator:
        #   - First iteration: stream_run()
        #   - Subsequent iterations: resume_run(answer)
        #
        # When an interrupt is encountered, we render a QuestionCard,
        #   wait for the user's answer, then start a new resume_run()
        #   iteration in the next loop cycle.
        current_stream: AsyncIterator[tuple[str, Any]] | None = None
        resume_answer: str | None = None
        # Track whether the streaming phase already rendered AI
        # content for the current node.  Prevents the updates phase
        # from creating a duplicate content block.
        streaming_ai_shown: bool = False
        # Track whether ANY AI content was ever streamed during the
        # entire workflow run.  Used to decide whether get_result()
        # should display a final response or skip it.
        ever_streamed_ai: bool = False

        try:
            while True:
                if self._cancelled:
                    break

                # Pick the appropriate stream for this iteration
                if current_stream is None:
                    # Phase 1: initial stream
                    current_stream = self._subagents_runner.stream_run(
                        user_request=str(user_message.content),
                        user_id=memory_user_id,
                        memory_context=memory_context,
                        config=stream_config,
                    )
                else:
                    # Phase 2+: resume with user answer
                    current_stream = self._subagents_runner.resume_run(
                        thread_id=self._session.session_id,
                        user_answer=resume_answer,
                    )
                    resume_answer = None

                # Iterate over the current stream
                hit_interrupt = False
                async for event_type, chunk in current_stream:
                    if self._cancelled:
                        break

                    await asyncio.sleep(0)

                    if event_type == "messages":
                        # Token-by-token streaming from the LLM
                        message_chunk, _ = chunk
                        if isinstance(message_chunk, AIMessageChunk):
                            streaming_ai_shown = True
                            ever_streamed_ai = True
                            incremental_text = message_chunk.content or ""
                            if incremental_text:
                                # First chunk creates the block;
                                # subsequent chunks stream into it.
                                if not self._current_ai_message:
                                    self._current_ai_message = message_chunk
                                    conv.add_agent_response(incremental_text)
                                else:
                                    self._current_ai_message += message_chunk
                                    await conv.stream_agent_chunk(incremental_text)

                    elif event_type == "updates":
                        # Complete node output – only process progress
                        # display and state tracking.  AI content was
                        # already rendered by the messages phase above.
                        self._current_ai_message = None

                        if isinstance(chunk, dict) and "__interrupt__" in chunk:
                            # HITL interrupt → render QuestionCard
                            answer = await self._handle_hitl_interrupt(chunk, conv)
                            if self._cancelled or answer is None:
                                break

                            # Prepare next iteration
                            resume_answer = answer
                            hit_interrupt = True
                            break  # Exit inner loop

                        # Process progress display and state tracking.
                        # AI content is NEVER re-displayed here.
                        final_state = self._process_updates_chunk(
                            chunk, conv,
                        )
                        # Reset for the next node
                        streaming_ai_shown = False

                if self._cancelled:
                    break

                # If we hit an interrupt, continue the outer loop
                # to start a resume_run() with the answer.
                if hit_interrupt:
                    continue

                # Stream finished normally → exit outer loop
                break

        except asyncio.CancelledError:
            self._cancelled = True
            conv.add_shell_result("$ [Subagents cancelled]")
            return
        except Exception as e:
            conv.add_agent_response(f"Subagents failed: {e}")
            return

        if self._cancelled:
            return

        # Extract and display final result
        # If the messages phase ever streamed AI content, the
        # supervisor's final response is already visible in the
        # chat – do NOT call add_agent_response again.
        # Only display via get_result() as a fallback when no
        # streaming ever occurred.
        if not ever_streamed_ai and final_state and not self._cancelled:
            result_text = self._subagents_runner.get_result(final_state)
            if result_text:
                conv.add_agent_response(result_text)
        elif not self._cancelled and not final_state:
            conv.add_agent_response(
                "Subagents completed but no final response was generated."
            )

    def _process_updates_chunk(
        self,
        chunk: dict[str, Any],
        conv: ToadConversation,
    ) -> dict[str, Any] | None:
        """Process an updates chunk for progress display and state tracking.

        AI content is NEVER displayed here – it has already been
        rendered by the ``messages`` streaming phase.  This method
        only handles:

        1. Progress display (subagent calls, tool results)
        2. Tool-call extraction (for subagent dispatch info)
        3. PlanView / WorkflowView sidebar updates
        4. Final-state tracking
        """
        for node_name, node_output in chunk.items():
            if node_output is None:
                continue

            # Skip interrupt metadata – its value is a tuple of
            # Interrupt objects, not a dict, so .get() would fail.
            # Interrupts are handled separately by _handle_hitl_interrupt.
            if node_name == "__interrupt__":
                continue

            # Guard: node_output must be a dict for .get() calls.
            # LangGraph astream(stream_mode="updates") normally yields
            # dicts, but edge cases (e.g. interrupt tuples that slip
            # through) would cause AttributeError on .get().
            if not isinstance(node_output, dict):
                continue

            # 1. Terminal progress display
            if node_name == "supervisor":
                messages = node_output.get("messages", [])
                for msg in messages:
                    if isinstance(msg, AIMessage):
                        # AI content was already streamed via messages
                        # events – do NOT call add_agent_response here.
                        # Only extract tool-call dispatch info.
                        if msg.tool_calls:
                            for tc in msg.tool_calls:
                                subagent_name = tc["name"]
                                conv.add_shell_result(
                                    f"  [supervisor] calling: {subagent_name}"
                                )
            elif node_name == "tools":
                conv.add_shell_result("  [tools] subagent completed")
            elif node_name == "question_handler":
                # question_handler only emits when it injects user answer
                messages = node_output.get("messages", [])
                if messages:
                    conv.add_shell_result("  [question_handler] user answer injected")

            # 2. Update PlanView sidebar
            subtasks = node_output.get("subtasks", [])
            if subtasks:
                self._update_plan_from_subtasks(subtasks)

            # 3. Update WorkflowView
            iteration = node_output.get("iteration_count", 0)
            wf_view = self._try_get_workflow_view()
            if wf_view:
                subtask_dicts = []
                for t in (subtasks or []):
                    subtask_dicts.append(
                        t.to_dict() if hasattr(t, 'to_dict') else t
                    )
                wf_view.update_status(
                    phase=node_name,
                    subtasks=subtask_dicts,
                    iteration=iteration,
                )

            return node_output

        return None

    async def _handle_hitl_interrupt(
        self,
        chunk: dict[str, Any],
        conv: ToadConversation,
    ) -> str | None:
        """Handle a HITL interrupt by rendering a QuestionCard and waiting.

        Args:
            chunk: The interrupt chunk containing ``__interrupt__`` key.
            conv: The ToadConversation widget.

        Returns:
            The user's answer string, or None if cancelled/timeout.
        """
        interrupts = chunk.get("__interrupt__", [])
        if not interrupts:
            return None

        # Extract the question payload from the first interrupt
        interrupt_value = interrupts[0].value if interrupts else None
        if interrupt_value is None:
            return None

        # The interrupt_value is the payload dict from question_handler
        question_text = interrupt_value.get("question", "Please clarify your request")
        options_list = interrupt_value.get("options", [])

        self._log.info(
            "hitl_interrupt_rendering",
            question=question_text,
            options_count=len(options_list),
        )

        # Render the QuestionCard in the TUI
        card = conv.add_question_card(question_text, options_list)

        # Disable the prompt input and focus the card so that
        # keyboard bindings (1-9, up/down, enter, escape) go to
        # the QuestionCard instead of the chat input.
        try:
            prompt = conv.query_one("#toad-prompt")
            prompt.set_hitl_mode(True)  # type: ignore[union-attr]
        except Exception:
            pass

        card.focus()

        # Wait for the user to answer
        answer = await self._wait_for_question_answer(card)

        # Re-enable the prompt input and restore focus
        try:
            prompt = conv.query_one("#toad-prompt")
            prompt.set_hitl_mode(False)  # type: ignore[union-attr]
        except Exception:
            pass

        self._log.info(
            "hitl_answer_received",
            answer_preview=str(answer)[:200] if answer else "(none/cancelled)",
        )

        return answer

    async def _wait_for_question_answer(self, card: QuestionCard) -> str | None:
        """Wait for the user to answer a QuestionCard.

        Uses the card's internal ``answer_future`` which resolves when
        the user confirms or cancels.  Periodically checks for
        cancellation during the wait.

        Args:
            card: The QuestionCard widget to wait on.

        Returns:
            The user's answer string, or None if cancelled.
        """
        try:
            # Wait with periodic cancellation checks
            while not card.answer_future.done():
                if self._cancelled:
                    return None
                try:
                    result = await asyncio.wait_for(
                        asyncio.shield(card.answer_future),
                        timeout=0.5,
                    )
                    return result
                except asyncio.TimeoutError:
                    continue
                except asyncio.CancelledError:
                    self._cancelled = True
                    return None

            return card.answer_future.result()
        finally:
            # No explicit cleanup needed - the future is internal
            # to the card widget which will be removed from the
            # DOM when the conversation continues.
            pass

    # ==================== Mode Management ====================

    def toggle_mode(self) -> str:
        """Toggle between single-agent and workflow mode."""
        if self.is_generating:
            return "Cannot switch mode while agent is running."

        workflow_enabled = get_config_section(['workflow', 'enabled'])
        if not (isinstance(workflow_enabled, bool) and workflow_enabled):
            return "Workflow mode is not enabled in config. Set workflow.enabled: true."

        old_mode = self._mode
        if self._mode == "single":
            self._mode = "workflow"
        else:
            self._mode = "single"

        self._log.info("mode_toggled", from_mode=old_mode, to_mode=self._mode)
        return self._mode

    def switch_agent_mode(self, mode: str) -> str:
        """Switch the active agent mode and persist it to config.yaml."""
        if self.is_generating:
            return "Cannot switch mode while agent is running."
        if mode not in ("single", "workflow", "subagents"):
            return f"Invalid mode: {mode!r}"

        try:
            set_agent_mode(mode)
        except Exception as e:
            return f"Failed to persist mode: {e}"

        max_iter = get_config_section(['workflow', 'max_fix_iterations'])
        max_iter = max_iter if isinstance(max_iter, int) else 3
        try:
            if mode == "workflow" and self._workflow_runner is None:
                self._workflow_runner = CodingWorkflowRunner(max_iterations=max_iter)
            elif mode == "subagents" and self._subagents_runner is None:
                self._subagents_runner = SubagentsWorkflowRunner(
                    max_iterations=max_iter,
                    checkpointer=self._session.checkpointer,
                )
        except Exception as e:
            return f"Failed to initialize {mode} runner: {e}"

        self._mode = mode
        self._log.info("agent_mode_switched", mode=mode)
        conv = self._conv()
        conv.add_shell_result(f"[Agent mode switched to: {mode}]")
        return mode

    def switch_chat_model(self, profile_name: str) -> str:
        """Activate the given profile and rebuild the coding agent in-place."""
        if self.is_generating:
            return "Cannot switch model while agent is running."
        try:
            activated = set_active_chat_model(profile_name)
        except KeyError:
            return f"Model profile not found: {profile_name!r}"
        except Exception as e:
            return f"Failed to persist model switch: {e}"

        try:
            self._coding_agent = create_coding_agent(
                plugin_tools=self._mcp_tools,
                checkpointer=self._session.checkpointer,
                memory_service=self._memory_service,
                tiered_memory=self._tiered_memory,
            )
            self._workflow_runner = None
            self._subagents_runner = None
            max_iter = get_config_section(['workflow', 'max_fix_iterations'])
            max_iter = max_iter if isinstance(max_iter, int) else 3
            if self._mode == "workflow":
                self._workflow_runner = CodingWorkflowRunner(max_iterations=max_iter)
            elif self._mode == "subagents":
                self._subagents_runner = SubagentsWorkflowRunner(
                    max_iterations=max_iter,
                    checkpointer=self._session.checkpointer,
                )
        except Exception as e:
            return f"Model activated in config but agent rebuild failed: {e}"

        conv = self._conv()
        model_name = activated.get("model", profile_name)
        conv.add_shell_result(
            f"[Chat model switched to: {profile_name} ({model_name})]"
        )
        self._log.info("chat_model_switched", profile=profile_name, model=model_name)
        return profile_name

    # ==================== Tool Call Handling ====================

    def _process_tool_call_message(self, message: AIMessage) -> None:
        """Handle tool calls from the agent - add ToolCallBlock to conversation."""
        if self._cancelled:
            return
        conv = self._conv()
        plan_view = self._try_get_plan_view()

        for tool_call in message.tool_calls:
            if self._cancelled:
                break
            tool_name = tool_call["name"]
            tool_args = tool_call["args"]
            tool_id = tool_call.get("id")

            self._log.info(
                "tool_call",
                tool=tool_name,
                tool_id=tool_id,
                args_preview=str(tool_args)[:500],
            )

            # Add tool call block to conversation
            block = conv.add_tool_call(tool_name, tool_args, tool_id)

            # Track terminal / file tool calls for result routing
            if tool_name in {"bash", "tree", "grep", "ls"} and tool_id:
                self._terminal_tool_calls.append(tool_id)
            elif tool_name in {"write", "edit"} and tool_id:
                self._file_modification_tool_calls[tool_id] = tool_args["path"]

            # Update plan view for todo_write
            if tool_name == "todo_write" and plan_view:
                plan_view.update_from_todos(tool_args.get("todos", []))

    def _process_invalid_tool_calls(
        self,
        converted_ids: list[str],
        message: AIMessage,
        conv: ToadConversation,
    ) -> None:
        """Display error blocks for invalid tool calls the middleware converted.

        The middleware moved entries from ``invalid_tool_calls`` into
        ``tool_calls`` and marked their ids in ``additional_kwargs``.
        We show them as distinct ``InvalidToolCallBlock`` widgets.
        """
        if self._cancelled:
            return
        converted_set = set(converted_ids)
        for tc in message.tool_calls:
            if tc.get("id") not in converted_set:
                continue
            tool_name = tc.get("name", "unknown")
            raw_args = str(tc.get("args", ""))
            err = tc.get("error") or "Invalid tool call arguments"
            conv.add_invalid_tool_call(tool_name, raw_args, err)
            self._log.info(
                "invalid_tool_call_displayed",
                tool=tool_name,
                args_preview=raw_args[:200],
            )

    def _process_tool_message(self, message: ToolMessage) -> None:
        """Handle tool results - attach to ToolCallBlock."""
        if self._cancelled:
            return
        conv = self._conv()
        tool_call_id = message.tool_call_id
        content_str = str(message.content)

        self._log.info(
            "tool_result",
            tool_call_id=tool_call_id,
            result_length=len(content_str),
            status=message.status if hasattr(message, 'status') else None,
        )

        if tool_call_id:
            # Route to the corresponding ToolCallBlock
            conv.add_tool_result(tool_call_id, content_str)

            # Clean up tracking lists
            if tool_call_id in self._terminal_tool_calls:
                self._terminal_tool_calls.remove(tool_call_id)
            if tool_call_id in self._file_modification_tool_calls:
                del self._file_modification_tool_calls[tool_call_id]

    def _try_get_workflow_view(self) -> WorkflowView | None:
        """Safely get the WorkflowView widget."""
        try:
            return self.app.query_one(WorkflowView)
        except Exception:
            return None

    def _try_get_plan_view(self) -> PlanView | None:
        """Safely get the PlanView widget."""
        try:
            return self.app.query_one("#plan-view", PlanView)
        except Exception:
            return None

    def _update_plan_from_subtasks(self, subtasks: list[Any]) -> None:
        """Update the PlanView from workflow subtasks."""
        plan_view = self._try_get_plan_view()
        if plan_view is None:
            return

        entries = []
        for t in subtasks:
            if hasattr(t, 'to_dict'):
                d = t.to_dict()
            elif isinstance(t, dict):
                d = t
            else:
                continue
            entries.append(d)

        if entries:
            plan_view.update_from_todos(entries)

    # ==================== History ====================

    async def save_current_history(self) -> None:
        """Save the current session state via SessionManager."""
        if self._coding_agent:
            await self._session.save_state(self._coding_agent)

    async def _get_memory_context_async(self, query: str) -> str:
        """Get memory context string for prompt injection."""
        if self._tiered_memory:
            context = self._tiered_memory.get_memory_context(query)
            try:
                long_term_results = await self._tiered_memory.search_long_term(
                    query, limit=3
                )
                if long_term_results:
                    lt_texts = [
                        f"- {r.memory.content[:200]}" for r in long_term_results
                    ]
                    context += "\n\n## Long-term Memory:\n" + "\n".join(lt_texts)
            except Exception:
                pass
            return context

        if self._memory_service and self._memory_service.is_enabled:
            try:
                return await self._memory_service.get_memory_context(query)
            except Exception:
                pass

        return ""

    # ==================== Formatting Helpers ====================

    def _format_tool_call_preview(
        self, tool_name: str, tool_args: dict[str, Any]
    ) -> str | None:
        """Format a tool call for display."""
        if tool_name == "bash":
            command = tool_args.get("command")
            return f"$ {command}" if command else "$ bash"
        if tool_name == "tree":
            path = tool_args.get("path") or "."
            max_depth = tool_args.get("max_depth")
            depth_part = f" --max-depth={max_depth}" if max_depth is not None else ""
            return f"$ tree {path}{depth_part}"
        if tool_name == "grep":
            pattern = tool_args.get("pattern")
            path = tool_args.get("path")
            parts: list[str] = ["$ grep"]
            if pattern:
                parts.append(str(pattern))
            if path:
                parts.append(str(path))
            return " ".join(parts)
        if tool_name == "ls":
            path = tool_args.get("path") or "."
            return f"$ ls {path}"
        return None

    # ==================== MCP & Config Watch ====================

    def _on_tools_updated(self, new_tools: list[Any]) -> None:
        """Callback when MCP tools are updated."""
        self._mcp_tools = new_tools

        if self._coding_agent:
            self._coding_agent = create_coding_agent(
                plugin_tools=self._mcp_tools,
                checkpointer=self._session.checkpointer,
                memory_service=self._memory_service,
                tiered_memory=self._tiered_memory,
            )

        conv = self._conv()
        tool_count = len(new_tools)
        conv.add_shell_result(
            f"[MCP tools reloaded: {tool_count} tool"
            f"{' is' if tool_count == 1 else 's are'} available]"
        )

    async def start_config_watch(self) -> None:
        """Start config file watcher."""
        if not self._config_watch_enabled:
            self._config_watch_enabled = True
            await self._mcp_manager.start_watching()

    async def stop_config_watch(self) -> None:
        """Stop config file watcher."""
        self._config_watch_enabled = False
        await self._mcp_manager.stop_watching()

    async def reload_mcp_tools(self) -> None:
        """Manually reload MCP tools."""
        conv = self._conv()
        conv.add_shell_result("$ Reloading MCP tools...")
        try:
            await self._mcp_manager.reload_tools()
            conv.add_shell_result("  MCP tools reloaded successfully.")
        except Exception as e:
            conv.add_shell_result(f"  Error reloading MCP tools: {e}")

    # ==================== Session Management ====================

    def clear_session(self) -> None:
        """Reset the agent session — delegates to SessionManager."""
        self._log.info("session_cleared", old_session_id=self._session.session_id)
        self._terminal_tool_calls = []
        self._file_modification_tool_calls = {}
        self._session.start_new_session()
        self._current_user_message = None
        self._current_ai_message = None

        # Clear tiered memory session
        if self._tiered_memory:
            self._tiered_memory.clear_session()
            self._tiered_memory.short_term.set_session(self._session.session_id)

        # Clear conversation
        conv = self._conv()
        conv.clear_conversation()

    async def load_session(self, session_id: SessionId, messages: list[AnyMessage]) -> None:
        """Load a previous session's messages into the UI.

        The checkpointer already holds the LangGraph state (via SqliteSaver).
        This method updates the in-memory tracking and rebuilds the conversation UI.
        """
        self._log.info("session_loaded", session_id=session_id, message_count=len(messages))

        if self._coding_agent:
            config = {"configurable": {"thread_id": session_id}}
            await self._coding_agent.aupdate_state(config, {'messages': messages})

        self._terminal_tool_calls = []
        self._file_modification_tool_calls = {}
        # Note: _session._session_id is set via start_new_session / init
        self._current_user_message = None
        self._current_ai_message = None

        # Update tiered memory session
        if self._tiered_memory:
            self._tiered_memory.short_term.set_session(session_id)

        self._restore_ui_from_messages(messages)

    def _restore_ui_from_messages(self, messages: list[AnyMessage]) -> None:
        """Rebuild conversation UI from message list.

        This is a pure UI concern — SessionManager only handles data.
        """
        conv = self._conv()
        conv.clear_conversation()
        for msg in messages:
            if isinstance(msg, HumanMessage):
                content = msg.content if isinstance(msg.content, str) else str(msg.content)
                conv.add_user_message(content)
            elif isinstance(msg, AIMessage):
                if msg.content:
                    conv.add_agent_response(msg.content)
                if msg.tool_calls:
                    for tc in msg.tool_calls:
                        conv.add_tool_call(tc["name"], tc["args"], tc.get("id"))

    # ==================== Checkpoint Sanitization ====================

    async def _sanitize_checkpoint(self) -> None:
        """Fix incomplete tool_call sequences in the checkpoint.

        When a conversation is cancelled mid-execution (after the LLM made
        tool_calls but before tool results were received), the checkpoint
        may contain AIMessages with ``tool_calls`` but no corresponding
        ``ToolMessage`` responses.  This causes a 400 error from the LLM
        API on the next turn because the API requires every ``tool_call_id``
        to have a matching ``ToolMessage``.

        This method scans the checkpoint state for incomplete sequences
        and clears the ``tool_calls`` on the offending AIMessages, matching
        the approach used by ``MemoryMiddleware._validate_and_fix_messages``.
        """
        config = self._session.session.config

        try:
            # Try the appropriate graph based on the current mode
            graph = None
            if self._mode == "subagents" and self._subagents_runner:
                graph = self._subagents_runner.workflow
            elif self._coding_agent:
                graph = self._coding_agent

            if graph is None:
                return

            state = await graph.aget_state(config)
            if not state or not hasattr(state, "values"):
                return

            messages = state.values.get("messages", [])
            if not messages:
                return

            fixed_messages = fix_incomplete_tool_calls(messages)
            if fixed_messages is not messages:
                await graph.aupdate_state(config, {"messages": fixed_messages})
                self._log.info(
                    "checkpoint_sanitized",
                    mode=self._mode,
                    session_id=self._session.session_id,
                )
        except Exception as e:
            self._log.warning("checkpoint_sanitization_failed", error=str(e))

    async def cleanup_sandbox(self) -> None:
        """Clean up sandbox resources and close checkpointer connection."""
        self._log.info("cleanup_started")
        if self._sandbox_manager:
            try:
                await self._sandbox_manager.cleanup()
            except Exception as e:
                self._log.warning("cleanup_failed", error=str(e))
        await self._session.close()

    async def cleanup(self) -> None:
        """Perform full cleanup of all resources before shutdown.

        Called by ``action_quit`` before calling ``app.exit()`` to ensure
        all async resources (MCP connections, sandbox, config watcher,
        checkpointer, tiered memory) are properly released before the
        event loop begins shutdown.  This prevents threads in the default
        executor from blocking indefinitely.
        """
        self._log.info("full_cleanup_started")

        # 1. Stop config file watcher (MCP hot-reload)
        await self.stop_config_watch()

        # 2. Close MCP client connections
        await self._mcp_manager.close()

        # 3. Clean up sandbox (Docker containers) and checkpointer DB
        await self.cleanup_sandbox()

        # 4. Reset shared shell
        try:
            from mini_opencode.services.shell import reset_shared_shell
            await reset_shared_shell()
        except Exception as e:
            self._log.warning("shell_reset_failed", error=str(e))

        self._log.info("full_cleanup_complete")
