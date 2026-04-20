"""AG-UI protocol endpoint for CopilotKit integration.

This module exposes the LangGraph CodingAgent as an AG-UI protocol
endpoint that CopilotKit frontend can connect to. It uses the official
``ag_ui`` Python SDK for proper event encoding.

Protocol flow:
1. Frontend sends RunAgentInput via POST
2. Backend converts input to LangChain HumanMessage
3. Backend calls agent.astream() and converts events
4. SSE stream sends AG-UI events back to frontend
"""

import json
import uuid
from typing import Any

import structlog
from ag_ui.core import (
    RunAgentInput,
    EventType,
    RunStartedEvent,
    RunFinishedEvent,
    RunErrorEvent,
    TextMessageStartEvent,
    TextMessageContentEvent,
    TextMessageEndEvent,
    ToolCallStartEvent,
    ToolCallArgsEvent,
    ToolCallEndEvent,
    StateSnapshotEvent,
    StateDeltaEvent,
)
from ag_ui.encoder import EventEncoder
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, StreamingResponse
from langchain_core.messages import AIMessage, AIMessageChunk, HumanMessage, ToolMessage

from mini_opencode.server.deps import get_agent, get_active_memory

logger = structlog.get_logger()

agui_router = APIRouter(tags=["ag-ui"])


@agui_router.get("/coding-agent")
async def coding_agent_info():
    """Agent discovery / health-check endpoint.

    CopilotKit runtime may send a GET request to the agent URL
    before running the agent. This endpoint returns basic metadata.

    Returns:
        JSON response with agent metadata.
    """
    return JSONResponse({
        "name": "coding_agent",
        "description": "Mini-OpenCode coding agent with LangGraph",
        "capabilities": ["agentic_chat"],
    })


@agui_router.get("/workflow-agent")
async def workflow_agent_info():
    """Agent discovery / health-check endpoint for the workflow agent."""
    return JSONResponse({
        "name": "workflow_agent",
        "description": "Mini-OpenCode multi-agent workflow (Plan-Code-Test-Fix)",
        "capabilities": ["agentic_chat"],
    })


@agui_router.post("/coding-agent")
async def coding_agent_endpoint(input_data: RunAgentInput, request: Request):
    """AG-UI protocol endpoint for the coding agent.

    This endpoint:
    1. Receives RunAgentInput from CopilotKit frontend
    2. Converts to LangChain messages
    3. Streams agent responses as AG-UI events

    Args:
        input_data: AG-UI RunAgentInput with messages and run metadata.
        request: The incoming HTTP request (used for Accept header).

    Returns:
        StreamingResponse with SSE events.
    """
    log = logger.bind(endpoint="coding-agent")
    accept_header = request.headers.get("accept")
    encoder = EventEncoder(accept=accept_header)

    thread_id = input_data.thread_id
    run_id = input_data.run_id

    log.info(
        "agui_request_received",
        thread_id=thread_id,
        run_id=run_id,
        message_count=len(input_data.messages),
    )

    # Extract the latest user message (text + images)
    user_content = ""
    image_blocks: list[dict[str, Any]] = []
    for msg in reversed(input_data.messages):
        if msg.role == "user":
            # Handle text content
            user_content = msg.content or ""
            # Handle image attachments from AG-UI message
            if hasattr(msg, 'images') and msg.images:
                for img in msg.images:
                    if isinstance(img, dict):
                        image_blocks.append(img)
                    elif isinstance(img, str):
                        # Assume base64 data
                        image_blocks.append({
                            "type": "image_url",
                            "image_url": {"url": img},
                        })
            break

    if not user_content:
        # No user message found
        async def empty_stream():
            yield encoder.encode(
                RunStartedEvent(
                    type=EventType.RUN_STARTED,
                    thread_id=thread_id,
                    run_id=run_id,
                )
            )
            yield encoder.encode(
                RunFinishedEvent(
                    type=EventType.RUN_FINISHED,
                    thread_id=thread_id,
                    run_id=run_id,
                )
            )

        return StreamingResponse(
            empty_stream(),
            media_type=encoder.get_content_type(),
        )

    async def event_generator():
        """Generate AG-UI events from LangGraph agent stream."""
        agent = get_agent()
        message_id = str(uuid.uuid4())

        # 1. RUN_STARTED event
        yield encoder.encode(
            RunStartedEvent(
                type=EventType.RUN_STARTED,
                thread_id=thread_id,
                run_id=run_id,
            )
        )

        # 2. STATE_SNAPSHOT - initial state
        yield encoder.encode(
            StateSnapshotEvent(
                type=EventType.STATE_SNAPSHOT,
                thread_id=thread_id,
                run_id=run_id,
                message_id=message_id,
                snapshot={
                    "status": "processing",
                    "currentStep": "thinking",
                },
            )
        )

        # 3. TEXT_MESSAGE_START
        text_started = False
        current_ai_content = ""

        try:
            # Build multi-modal content if images are present
            from mini_opencode.services.multimodal import get_multimodal_processor

            processor = get_multimodal_processor()

            if image_blocks:
                # Multi-modal message with images
                content_blocks = processor.build_multimodal_content(
                    text=user_content,
                    image_blocks=image_blocks,
                )
                user_message = HumanMessage(content=content_blocks)
            else:
                # Text-only message
                user_message = HumanMessage(content=user_content)

            async for event_type, chunk in agent.astream(
                {"messages": [user_message]},
                stream_mode=["messages", "updates"],
                config={"recursion_limit": 100, "thread_id": thread_id},
            ):
                if event_type == "messages":
                    message_chunk, _ = chunk
                    if isinstance(message_chunk, AIMessageChunk):
                        delta = message_chunk.content
                        if delta and isinstance(delta, str) and delta.strip():
                            # Emit TEXT_MESSAGE_START on first content
                            if not text_started:
                                yield encoder.encode(
                                    TextMessageStartEvent(
                                        type=EventType.TEXT_MESSAGE_START,
                                        message_id=message_id,
                                        role="assistant",
                                    )
                                )
                                text_started = True

                            current_ai_content += delta
                            yield encoder.encode(
                                TextMessageContentEvent(
                                    type=EventType.TEXT_MESSAGE_CONTENT,
                                    message_id=message_id,
                                    delta=delta,
                                )
                            )

                elif event_type == "updates":
                    roles = chunk.keys()
                    for role in roles:
                        messages_list = chunk[role].get("messages", [])
                        for message in messages_list:
                            if isinstance(message, AIMessage) and message.tool_calls:
                                # Send tool call events
                                for tc in message.tool_calls:
                                    tool_id = tc.get("id", str(uuid.uuid4()))
                                    tool_name = tc.get("name", "")
                                    tool_args = tc.get("args", {})

                                    yield encoder.encode(
                                        ToolCallStartEvent(
                                            type=EventType.TOOL_CALL_START,
                                            message_id=message_id,
                                            tool_call_id=tool_id,
                                            tool_call_name=tool_name,
                                        )
                                    )
                                    yield encoder.encode(
                                        ToolCallArgsEvent(
                                            type=EventType.TOOL_CALL_ARGS,
                                            message_id=message_id,
                                            tool_call_id=tool_id,
                                            delta=json.dumps(tool_args),
                                        )
                                    )
                                    yield encoder.encode(
                                        ToolCallEndEvent(
                                            type=EventType.TOOL_CALL_END,
                                            message_id=message_id,
                                            tool_call_id=tool_id,
                                        )
                                    )

                            elif isinstance(message, ToolMessage):
                                yield encoder.encode(
                                    StateDeltaEvent(
                                        type=EventType.STATE_DELTA,
                                        message_id=message_id,
                                        delta=[
                                            {
                                                "op": "add",
                                                "path": "/lastToolResult",
                                                "value": {
                                                    "toolCallId": message.tool_call_id,
                                                    "content": str(message.content)[:500],
                                                },
                                            },
                                        ],
                                    )
                                )

            # End the text message if we started one
            if text_started:
                yield encoder.encode(
                    TextMessageEndEvent(
                        type=EventType.TEXT_MESSAGE_END,
                        message_id=message_id,
                    )
                )

        except Exception as e:
            log.error("agent_stream_error", error=str(e))
            yield encoder.encode(
                RunErrorEvent(
                    type=EventType.RUN_ERROR,
                    message=f"Agent stream error: {e}",
                    code="agent_error",
                )
            )

        # 4. STATE_SNAPSHOT - final state
        yield encoder.encode(
            StateSnapshotEvent(
                type=EventType.STATE_SNAPSHOT,
                thread_id=thread_id,
                run_id=run_id,
                message_id=message_id,
                snapshot={
                    "status": "completed",
                    "currentStep": "done",
                },
            )
        )

        # 5. RUN_FINISHED event
        yield encoder.encode(
            RunFinishedEvent(
                type=EventType.RUN_FINISHED,
                thread_id=thread_id,
                run_id=run_id,
            )
        )

        # Save conversation to memory
        try:
            memory = get_active_memory()
            if memory and hasattr(memory, "add_message"):
                memory.add_message(
                    user_content,
                    metadata={"role": "human", "thread_id": thread_id},
                )
        except Exception:
            pass

    return StreamingResponse(
        event_generator(),
        media_type=encoder.get_content_type(),
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@agui_router.post("/workflow-agent")
async def workflow_agent_endpoint(input_data: RunAgentInput, request: Request):
    """AG-UI protocol endpoint for the workflow (multi-agent) mode.

    This endpoint runs the Plan-Code-Test-Fix workflow and streams
    progress updates as AG-UI events.

    Args:
        input_data: AG-UI RunAgentInput with messages and run metadata.
        request: The incoming HTTP request (used for Accept header).

    Returns:
        StreamingResponse with SSE events.
    """
    log = logger.bind(endpoint="workflow-agent")
    accept_header = request.headers.get("accept")
    encoder = EventEncoder(accept=accept_header)

    thread_id = input_data.thread_id
    run_id = input_data.run_id

    # Extract user request (text + images)
    user_request = ""
    wf_image_blocks: list[dict[str, Any]] = []
    for msg in reversed(input_data.messages):
        if msg.role == "user":
            user_request = msg.content or ""
            if hasattr(msg, 'images') and msg.images:
                for img in msg.images:
                    if isinstance(img, dict):
                        wf_image_blocks.append(img)
                    elif isinstance(img, str):
                        wf_image_blocks.append({
                            "type": "image_url",
                            "image_url": {"url": img},
                        })
            break

    # If images present, append description to request
    if wf_image_blocks:
        user_request += f"\n[User attached {len(wf_image_blocks)} image(s)]"

    async def event_generator():
        message_id = str(uuid.uuid4())

        yield encoder.encode(
            RunStartedEvent(
                type=EventType.RUN_STARTED,
                thread_id=thread_id,
                run_id=run_id,
            )
        )

        yield encoder.encode(
            StateSnapshotEvent(
                type=EventType.STATE_SNAPSHOT,
                thread_id=thread_id,
                run_id=run_id,
                message_id=message_id,
                snapshot={
                    "status": "planning",
                    "phase": "planner",
                    "subtasks": [],
                },
            )
        )

        try:
            from mini_opencode.agents.workflow import CodingWorkflowRunner

            runner = CodingWorkflowRunner()
            result = await runner.run(
                user_request=user_request,
                config={"recursion_limit": 50},
            )

            # Stream workflow progress
            subtasks = result.get("subtasks", [])
            for task in subtasks:
                task_dict = task.to_dict() if hasattr(task, "to_dict") else task
                yield encoder.encode(
                    StateDeltaEvent(
                        type=EventType.STATE_DELTA,
                        message_id=message_id,
                        delta=[
                            {
                                "op": "add",
                                "path": "/subtasks/-",
                                "value": task_dict,
                            },
                        ],
                    )
                )

            # Text message for final response
            final_response = runner.get_result(result)
            yield encoder.encode(
                TextMessageStartEvent(
                    type=EventType.TEXT_MESSAGE_START,
                    message_id=message_id,
                    role="assistant",
                )
            )
            yield encoder.encode(
                TextMessageContentEvent(
                    type=EventType.TEXT_MESSAGE_CONTENT,
                    message_id=message_id,
                    delta=final_response,
                )
            )
            yield encoder.encode(
                TextMessageEndEvent(
                    type=EventType.TEXT_MESSAGE_END,
                    message_id=message_id,
                )
            )

        except Exception as e:
            log.error("workflow_error", error=str(e))
            yield encoder.encode(
                RunErrorEvent(
                    type=EventType.RUN_ERROR,
                    message=f"Workflow error: {e}",
                    code="workflow_error",
                )
            )

        yield encoder.encode(
            StateSnapshotEvent(
                type=EventType.STATE_SNAPSHOT,
                thread_id=thread_id,
                run_id=run_id,
                message_id=message_id,
                snapshot={
                    "status": "completed",
                    "phase": "done",
                },
            )
        )

        yield encoder.encode(
            RunFinishedEvent(
                type=EventType.RUN_FINISHED,
                thread_id=thread_id,
                run_id=run_id,
            )
        )

    return StreamingResponse(
        event_generator(),
        media_type=encoder.get_content_type(),
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
