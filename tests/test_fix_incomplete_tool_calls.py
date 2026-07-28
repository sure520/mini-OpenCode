"""Tests for fix_incomplete_tool_calls: placeholder ToolMessage injection.

The shared function lives in mini_opencode.agents.middleware.message_validation
and is used by both subagents_workflow.py and agent_controller.py.
"""

from __future__ import annotations

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from mini_opencode.agents.middleware.message_validation import fix_incomplete_tool_calls


# ===================================================================
# Core: fix_incomplete_tool_calls
# ===================================================================


class TestFixIncompleteToolCalls:
    """Unit tests for fix_incomplete_tool_calls."""

    def test_no_messages(self) -> None:
        """Empty list returns empty list."""
        assert fix_incomplete_tool_calls([]) == []

    def test_no_tool_calls(self) -> None:
        """Messages without tool_calls pass through unchanged."""
        msgs: list = [
            HumanMessage(content="hello"),
            AIMessage(content="hi there"),
        ]
        result = fix_incomplete_tool_calls(msgs)
        assert result is msgs  # Same object returned

    def test_complete_sequence_no_fix(self) -> None:
        """When all tool_calls have ToolMessages, no fix is needed."""
        msgs = [
            HumanMessage(content="do something"),
            AIMessage(
                content="",
                tool_calls=[{"id": "call_1", "name": "bash", "args": {"command": "ls"}}],
            ),
            ToolMessage(content="file1.txt\nfile2.txt", tool_call_id="call_1"),
        ]
        result = fix_incomplete_tool_calls(msgs)
        assert result is msgs  # Unchanged

    def test_missing_single_tool_message(self) -> None:
        """AIMessage with one tool_call but no ToolMessage gets a placeholder."""
        msgs = [
            HumanMessage(content="explore the codebase"),
            AIMessage(
                content="",
                tool_calls=[{"id": "call_abc", "name": "call_explore_agent", "args": {"query": "structure"}}],
            ),
        ]
        result = fix_incomplete_tool_calls(msgs)
        assert len(result) == 3
        assert result[0] is msgs[0]
        assert result[1] is msgs[1]
        assert isinstance(result[2], ToolMessage)
        assert result[2].tool_call_id == "call_abc"
        assert "cancelled" in result[2].content.lower()

    def test_missing_multiple_tool_messages(self) -> None:
        """AIMessage with multiple tool_calls, some missing ToolMessages."""
        msgs = [
            HumanMessage(content="help"),
            AIMessage(
                content="",
                tool_calls=[
                    {"id": "call_1", "name": "bash", "args": {"command": "ls"}},
                    {"id": "call_2", "name": "call_explore_agent", "args": {"query": "structure"}},
                ],
            ),
            ToolMessage(content="file1.txt", tool_call_id="call_1"),
            # call_2 is missing its ToolMessage
        ]
        result = fix_incomplete_tool_calls(msgs)
        assert len(result) == 4
        # Placeholder for call_2 is inserted right after the AIMessage (index 2),
        # then the existing ToolMessage for call_1 follows (index 3).
        # Both ToolMessages are consecutive after the AIMessage, which
        # satisfies the API requirement.
        assert isinstance(result[2], ToolMessage)
        assert result[2].tool_call_id == "call_2"
        assert "cancelled" in result[2].content.lower()
        assert isinstance(result[3], ToolMessage)
        assert result[3].tool_call_id == "call_1"

    def test_all_missing_tool_messages(self) -> None:
        """AIMessage with tool_calls but zero ToolMessages."""
        msgs = [
            HumanMessage(content="do it all"),
            AIMessage(
                content="",
                tool_calls=[
                    {"id": "tc_1", "name": "bash", "args": {"command": "echo hi"}},
                    {"id": "tc_2", "name": "read", "args": {"path": "/tmp/test"}},
                ],
            ),
        ]
        result = fix_incomplete_tool_calls(msgs)
        assert len(result) == 4
        assert isinstance(result[2], ToolMessage)
        assert result[2].tool_call_id == "tc_1"
        assert isinstance(result[3], ToolMessage)
        assert result[3].tool_call_id == "tc_2"

    def test_two_aimessages_both_incomplete(self) -> None:
        """Multiple AIMessages with incomplete tool_call sequences."""
        msgs = [
            HumanMessage(content="step 1"),
            AIMessage(
                content="",
                tool_calls=[{"id": "a1", "name": "bash", "args": {"command": "ls"}}],
            ),
            # Missing ToolMessage for a1
            HumanMessage(content="step 2"),
            AIMessage(
                content="",
                tool_calls=[{"id": "b1", "name": "read", "args": {"path": "/tmp"}}],
            ),
            # Missing ToolMessage for b1
        ]
        result = fix_incomplete_tool_calls(msgs)
        assert len(result) == 6  # 4 original + 2 placeholders
        # Placeholder for a1 should be right after the first AIMessage (index 1)
        assert isinstance(result[2], ToolMessage)
        assert result[2].tool_call_id == "a1"
        # Placeholder for b1 should be right after the second AIMessage (index 4)
        assert isinstance(result[5], ToolMessage)
        assert result[5].tool_call_id == "b1"

    def test_mixed_complete_and_incomplete(self) -> None:
        """First AIMessage complete, second incomplete."""
        msgs = [
            HumanMessage(content="go"),
            AIMessage(
                content="",
                tool_calls=[{"id": "ok_1", "name": "bash", "args": {"command": "echo hi"}}],
            ),
            ToolMessage(content="hi", tool_call_id="ok_1"),
            AIMessage(
                content="",
                tool_calls=[{"id": "miss_1", "name": "bash", "args": {"command": "echo bye"}}],
            ),
            # Missing ToolMessage for miss_1
        ]
        result = fix_incomplete_tool_calls(msgs)
        assert len(result) == 5
        # ok_1 is satisfied, no placeholder needed
        # Placeholder for miss_1 should be at the end
        assert isinstance(result[4], ToolMessage)
        assert result[4].tool_call_id == "miss_1"

    def test_human_message_after_cancelled_tool_call(self) -> None:
        """Simulates the exact scenario: cancel + new user message."""
        msgs = [
            HumanMessage(content="Help me code X"),
            AIMessage(
                content="",
                tool_calls=[{"id": "call_explore", "name": "call_explore_agent", "args": {"query": "structure"}}],
            ),
            # No ToolMessage — user cancelled before tool completed
            HumanMessage(content="Now do Y"),
        ]
        result = fix_incomplete_tool_calls(msgs)
        assert len(result) == 4
        # Placeholder should be inserted right after the AIMessage (before the new HumanMessage)
        assert isinstance(result[2], ToolMessage)
        assert result[2].tool_call_id == "call_explore"
        # The new HumanMessage should come after the placeholder
        assert isinstance(result[3], HumanMessage)
        assert result[3].content == "Now do Y"


# ===================================================================
# agent_controller imports the shared function
# ===================================================================


class TestAgentControllerUsesSharedFunction:
    """Verify agent_controller imports the shared function correctly."""

    def test_imports_from_shared_module(self) -> None:
        """AgentController uses fix_incomplete_tool_calls from shared module."""
        from mini_opencode.cli.controllers.agent_controller import AgentController

        # The controller module should import the shared function
        import mini_opencode.cli.controllers.agent_controller as ac_mod
        assert hasattr(ac_mod, 'fix_incomplete_tool_calls')

    def test_sanitize_checkpoint_uses_shared_function(self) -> None:
        """_sanitize_checkpoint delegates to the shared function."""
        # Verify the function is the same object as the one from the shared module
        import mini_opencode.cli.controllers.agent_controller as ac_mod
        from mini_opencode.agents.middleware.message_validation import fix_incomplete_tool_calls as shared_fn

        assert ac_mod.fix_incomplete_tool_calls is shared_fn
