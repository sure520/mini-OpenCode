"""Toad-style UI components for mini-OpenCode.

Implements a single-column conversation flow with collapsible sidebar,
inspired by Will McGugan's Toad terminal AI interface.
"""

from .toad_block import (
    AgentResponseBlock,
    DiffBlock,
    FileContentBlock,
    QuestionCard,
    ShellResultBlock,
    ToolCallBlock,
    UserInputBlock,
)
from .slash_command_menu import SlashCommandMenu
from .toad_conversation import ToadConversation
from .toad_prompt import ToadPrompt
from .toad_sidebar import SideBar
from .toad_throbber import Throbber
from .plan_view import PlanView

__all__ = [
    "AgentResponseBlock",
    "DiffBlock",
    "FileContentBlock",
    "QuestionCard",
    "ShellResultBlock",
    "SideBar",
    "SlashCommandMenu",
    "Throbber",
    "ToadConversation",
    "ToadPrompt",
    "ToolCallBlock",
    "PlanView",
    "UserInputBlock",
]
