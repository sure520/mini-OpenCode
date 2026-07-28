"""Tests for ConversationExporter service."""

import json
from pathlib import Path

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from mini_opencode.services.conversation_exporter import ConversationExporter


@pytest.fixture
def sample_messages() -> list:
    """A realistic conversation with human, AI, and tool messages."""
    return [
        HumanMessage(content="Read the file main.py"),
        AIMessage(
            content="I'll read that file for you.",
            tool_calls=[
                {"name": "read_file", "args": {"path": "main.py"}, "id": "tc_1"},
            ],
        ),
        ToolMessage(
            content="print('hello world')",
            name="read_file",
            tool_call_id="tc_1",
            status="success",
        ),
        AIMessage(content="The file contains a simple print statement."),
    ]


class TestToMarkdown:
    def test_basic_output(self, sample_messages: list) -> None:
        md = ConversationExporter.to_markdown(sample_messages, "Test Session")
        assert "# Conversation Export" in md
        assert "**Title:** Test Session" in md
        assert "## User" in md
        assert "## Assistant" in md
        assert "Read the file main.py" in md

    def test_tool_message_collapsed(self, sample_messages: list) -> None:
        md = ConversationExporter.to_markdown(sample_messages)
        assert "<details>" in md
        assert "read_file" in md
        assert "(success)" in md

    def test_tool_call_rendered(self, sample_messages: list) -> None:
        md = ConversationExporter.to_markdown(sample_messages)
        assert "Tool Call: `read_file`" in md
        assert '"path": "main.py"' in md

    def test_empty_messages(self) -> None:
        md = ConversationExporter.to_markdown([])
        assert "# Conversation Export" in md
        assert "## User" not in md

    def test_long_tool_output_truncated(self) -> None:
        long_content = "x" * 500
        msgs = [ToolMessage(content=long_content, name="bash", tool_call_id="tc_2")]
        md = ConversationExporter.to_markdown(msgs)
        assert "truncated" in md
        # Should not contain the full 500 chars inline
        assert "x" * 500 not in md

    def test_multimodal_content(self) -> None:
        msg = HumanMessage(
            content=[{"type": "text", "text": "Describe this image"}]
        )
        md = ConversationExporter.to_markdown([msg])
        assert "Describe this image" in md

    def test_no_title(self) -> None:
        md = ConversationExporter.to_markdown([HumanMessage(content="hi")])
        assert "**Title:**" not in md


class TestToJson:
    def test_valid_json(self, sample_messages: list) -> None:
        result = ConversationExporter.to_json(sample_messages, "sess_1", "Title")
        data = json.loads(result)
        assert data["session_id"] == "sess_1"
        assert data["title"] == "Title"
        assert data["message_count"] == 4
        assert len(data["messages"]) == 4

    def test_roles(self, sample_messages: list) -> None:
        result = ConversationExporter.to_json(sample_messages)
        data = json.loads(result)
        roles = [m["role"] for m in data["messages"]]
        assert roles == ["user", "assistant", "tool", "assistant"]

    def test_tool_fields(self, sample_messages: list) -> None:
        result = ConversationExporter.to_json(sample_messages)
        data = json.loads(result)
        tool_msg = data["messages"][2]
        assert tool_msg["role"] == "tool"
        assert tool_msg["tool_name"] == "read_file"
        assert tool_msg["tool_call_id"] == "tc_1"
        assert tool_msg["status"] == "success"

    def test_assistant_tool_calls(self, sample_messages: list) -> None:
        result = ConversationExporter.to_json(sample_messages)
        data = json.loads(result)
        ai_msg = data["messages"][1]
        assert "tool_calls" in ai_msg
        assert ai_msg["tool_calls"][0]["name"] == "read_file"

    def test_empty_messages(self) -> None:
        result = ConversationExporter.to_json([], "s1")
        data = json.loads(result)
        assert data["message_count"] == 0

    def test_exported_at_field(self, sample_messages: list) -> None:
        result = ConversationExporter.to_json(sample_messages)
        data = json.loads(result)
        assert "exported_at" in data


class TestExportToFile:
    def test_creates_file(self, tmp_path: Path) -> None:
        path = ConversationExporter.export_to_file(
            "# Test", "md", tmp_path, "session_abc"
        )
        assert path.exists()
        assert path.suffix == ".md"
        assert "session_abc" in path.name
        assert path.read_text(encoding="utf-8") == "# Test"

    def test_json_extension(self, tmp_path: Path) -> None:
        path = ConversationExporter.export_to_file(
            "{}", "json", tmp_path, "sess_1"
        )
        assert path.suffix == ".json"

    def test_creates_exports_dir(self, tmp_path: Path) -> None:
        project = tmp_path / "new_project"
        project.mkdir()
        path = ConversationExporter.export_to_file(
            "content", "md", project, "s1"
        )
        assert (project / "exports").is_dir()
        assert path.parent == project / "exports"

    def test_long_session_id_truncated(self, tmp_path: Path) -> None:
        long_id = "a" * 50
        path = ConversationExporter.export_to_file(
            "x", "md", tmp_path, long_id
        )
        # Session ID in filename should be truncated to 16 chars
        assert "a" * 16 in path.name


class TestExtractText:
    def test_string_content(self) -> None:
        msg = HumanMessage(content="hello")
        assert ConversationExporter._extract_text(msg) == "hello"

    def test_list_content_with_text(self) -> None:
        msg = HumanMessage(content=[{"type": "text", "text": "extracted"}])
        assert ConversationExporter._extract_text(msg) == "extracted"

    def test_list_content_with_string(self) -> None:
        msg = HumanMessage(content=["plain string"])
        assert ConversationExporter._extract_text(msg) == "plain string"

    def test_empty_content(self) -> None:
        msg = HumanMessage(content="")
        assert ConversationExporter._extract_text(msg) == ""
