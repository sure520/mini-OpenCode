"""Shared streaming output handler for dual-stream LangGraph rendering.

Used by both single-agent and subagents modes to process
``stream_mode=["messages", "updates"]`` events consistently.
"""

from dataclasses import dataclass

from langchain_core.messages import AIMessageChunk
from mini_opencode.cli.components.toad import ToadConversation


@dataclass
class StreamContext:
    """Tracks the state of a single streaming LLM response."""
    current_ai_message: AIMessageChunk | None = None
    streaming_ai_shown: bool = False


class StreamingHandler:
    """Handles token-by-token streaming output from LLM responses.

    Used by both ``_handle_single_agent_input`` and
    ``_handle_subagents_input`` to render ``AIMessageChunk`` tokens
    in real-time via ``MarkdownStream``, while tracking whether
    content has already been displayed so the ``updates`` phase
    does not create duplicate blocks.
    """

    def __init__(self, conv: ToadConversation):
        self._conv = conv
        self._ctx = StreamContext()

    async def process_token_chunk(self, message_chunk: AIMessageChunk) -> None:
        """Process a single AIMessageChunk token.

        First chunk creates the ``AgentResponseBlock`` via
        ``add_agent_response``; subsequent chunks stream into the
        active ``MarkdownStream`` via ``stream_agent_chunk``.
        """
        self._ctx.streaming_ai_shown = True
        incremental_text = message_chunk.content or ""
        if self._ctx.current_ai_message is None:
            self._ctx.current_ai_message = message_chunk
            self._conv.add_agent_response(incremental_text)
        else:
            self._ctx.current_ai_message += message_chunk
            if incremental_text:
                await self._conv.stream_agent_chunk(incremental_text)

    @property
    def should_show_content(self) -> bool:
        """Return True if the ``updates`` phase should display AI content.

        When ``streaming_ai_shown`` is True, the content has already
        been rendered via the ``messages`` streaming phase.
        """
        return not self._ctx.streaming_ai_shown

    @property
    def streaming_ai_shown(self) -> bool:
        return self._ctx.streaming_ai_shown

    def reset_for_next_node(self) -> None:
        """Reset tracking state between node updates.

        Called after all messages in a node have been processed so
        the next node starts fresh.
        """
        self._ctx.current_ai_message = None
        self._ctx.streaming_ai_shown = False
