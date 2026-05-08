import json

from langchain_core.messages import (
    AIMessage,
    AnyMessage,
    HumanMessage,
    ToolCall,
    ToolMessage,
)
from textual.app import ComposeResult
from textual.widgets import Markdown, Static


class MessageItemView(Static):
    """Single message item in the chat"""

    DEFAULT_CSS = """
    MessageItemView {
        width: 100%;
        height: auto;
        padding: 1;
        content-align: left top;
    }

    MessageItemView .message-header {
        color: $text-muted;
        text-style: dim;
        width: 100%;
    }

    MessageItemView .image-indicator {
        color: $accent;
        text-style: bold;
        margin-top: 1;
        width: 100%;
    }

    MessageItemView .image-detail {
        color: $text-muted;
        text-style: italic;
        margin-left: 2;
        width: 100%;
    }

    MessageItemView.tool_calls_only {
        padding: 0 1;
    }

    MessageItemView .tool_call {
        color: $text-muted;
        text-style: dim;
        width: 100%;
    }

    MessageItemView .margin_top_1.tool_call {
        margin-top: 1;
    }

    MessageItemView #markdown {
        padding: 0 1 0 3;
        margin: 0;
    }
    """

    def __init__(self, message: AnyMessage, display_header: bool = True, **kwargs):
        super().__init__(**kwargs)
        self.message = message
        self.add_class(message.type)
        self.display_header = display_header

    def compose(self) -> ComposeResult:
        """Compose the message item"""
        if self.display_header:
            header = None
            if isinstance(self.message, HumanMessage):
                header = "[bold cyan]👤 You[/bold cyan]"
            elif isinstance(self.message, AIMessage):
                header = "[bold green]⌨️ mini-OpenCode[/bold green]"
            if header:
                yield Static(header, classes="message-header")

        # Extract text and check for multi-modal content
        text_content, image_count = self._extract_content_info()

        final_action = (
            isinstance(self.message, AIMessage)
            and text_content != ""
            and (not self.message.tool_calls or len(self.message.tool_calls) == 0)
        )

        # For AIMessage, always yield a Markdown widget if it's not a ToolMessage
        # to support streaming content updates.
        if not isinstance(self.message, ToolMessage):
            yield Markdown(
                text_content,
                id="markdown",
                classes=f"message-content{' final' if final_action else ''}",
            )

        # Show image indicator for multi-modal messages
        if image_count > 0:
            image_label = "image" if image_count == 1 else "images"
            yield Static(
                f"🖼️  {image_count} {image_label} attached",
                classes="image-indicator",
            )

        if isinstance(self.message, AIMessage):
            if self.message.tool_calls:
                if text_content == "" and not self.display_header:
                    self.add_class("tool_calls_only")
                yield from self._compose_tool_calls()

    def _extract_content_info(self) -> tuple[str, int]:
        """Extract text content and image count from message.

        Returns:
            Tuple of (text_content, image_count).
        """
        content = self.message.content
        if isinstance(content, str):
            return (content.strip() if content else "", 0)

        if isinstance(content, list):
            # Multi-modal content blocks
            texts: list[str] = []
            image_count = 0
            for block in content:
                if isinstance(block, dict):
                    if block.get("type") == "text":
                        texts.append(block.get("text", ""))
                    elif block.get("type") == "image_url":
                        image_count += 1
            return ("\n".join(texts).strip(), image_count)

        return ("", 0)

    def _compose_tool_calls(self) -> ComposeResult:
        """Compose tool calls for AIMessage"""
        if not isinstance(self.message, AIMessage) or not self.message.tool_calls:
            return

        if isinstance(self.message.content, str):
            text_content = self.message.content.strip() if self.message.content else ""
        else:
            text_content = ""
        for tool_call in self.message.tool_calls:
            margin_top = 0
            if text_content and tool_call == self.message.tool_calls[0]:
                margin_top = 1
            yield Static(
                self.render_tool_call(tool_call),
                classes=f"tool_call margin_top_{margin_top}",
            )

    def update_message(self, message: AnyMessage, update_tools: bool = True) -> None:
        """Update the message and its visual representation"""
        self.message = message
        text_content, _ = self._extract_content_info()

        try:
            markdown = self.query_one("#markdown", Markdown)
            markdown.update(text_content)
        except Exception:
            # If markdown wasn't created yet (e.g. for ToolMessage), skip
            pass

        # For tool calls, we refresh the tool calls section only if requested
        if (
            update_tools
            and isinstance(self.message, AIMessage)
            and self.message.tool_calls
        ):
            # Remove existing tool calls
            for child in self.query(".tool_call"):
                child.remove()

            # Mount new tool calls
            for tool_call in self.message.tool_calls:
                margin_top = 0
                if text_content and tool_call == self.message.tool_calls[0]:
                    margin_top = 1
                self.mount(
                    Static(
                        self.render_tool_call(tool_call),
                        classes=f"tool_call margin_top_{margin_top}",
                    )
                )

            if text_content == "" and not self.display_header:
                self.add_class("tool_calls_only")
            else:
                self.remove_class("tool_calls_only")

    def render_tool_call(self, tool_call: ToolCall) -> str:
        name = tool_call["name"]
        args = tool_call["args"]
        match name:
            case "bash":
                return f"💻 Execute command: {args['command']}"
            case "todo_write":
                return "📌 Update to-do list"
            case "read":
                return f"👁️  Read file: {args['path']}"
            case "write":
                return f"✏️  Write file: {args['path']}"
            case "edit":
                return f"✏️  Edit file: {args['path']}"
            case "grep":
                path = args.get("path") or "."
                return f"🔍 Search files: {args['pattern']} in {path}"
            case "ls":
                match_str = f" with {args['match']}" if args.get("match") else ""
                return f"🗂️ List files: {args['path']}{match_str}"
            case "tree":
                path = args.get("path") or "."
                depth = (
                    f" --max-depth={args['max_depth']}" if args.get("max_depth") else ""
                )
                return f"🔍 Explore project structure: {path}{depth}"
            case "web_search":
                return f"🔍 Web search: {args['query']}"
            case "web_crawl":
                return f"🔍 Web crawl: {args['url']}"
            case _:
                return f"🛠️ Use MCP tool: {name}({json.dumps(args)})"
