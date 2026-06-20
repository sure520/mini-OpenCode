"""Bottom status bar showing token usage, cost, and session info.

Docked above the Textual Footer, this bar displays real-time
statistics updated after each LLM turn.
"""

from __future__ import annotations

from typing import Any

from textual.app import ComposeResult
from textual.containers import Horizontal
from textual.widgets import Static


class StatusBar(Horizontal):
    """Bottom status bar for token/cost display.

    Usage in MainScreen::

        yield StatusBar(id="status-bar")

    Update via::

        status_bar = self.query_one("#status-bar", StatusBar)
        status_bar.update_token_info(summary_dict)
    """

    DEFAULT_CSS = """
    StatusBar {
        dock: bottom;
        height: 1;
        background: $accent;
        color: $text;
        padding: 0 1;
    }

    StatusBar Static {
        width: auto;
        padding: 0 2;
        color: $text;
    }

    StatusBar #status-tokens {
        min-width: 18;
    }

    StatusBar #status-cost {
        min-width: 14;
    }

    StatusBar #status-mode {
        min-width: 12;
    }

    StatusBar #status-context {
        min-width: 14;
    }
    """

    def compose(self) -> ComposeResult:
        yield Static("Tokens: —", id="status-tokens")
        yield Static("Cost: —", id="status-cost")
        yield Static("Mode: —", id="status-mode")
        yield Static("", id="status-context")

    def update_token_info(self, summary: dict[str, Any]) -> None:
        """Update displayed token statistics.

        Args:
            summary: Dict from ``TokenTracker.get_summary()``.
        """
        total = summary.get("total_tokens", 0)
        cost = summary.get("estimated_cost_usd", 0.0)
        model = summary.get("model", "")
        ctx_pct = summary.get("context_usage_pct")

        try:
            tokens_widget = self.query_one("#status-tokens", Static)
            tokens_widget.update(f"Tokens: {total:,}")
        except Exception:
            pass

        try:
            cost_widget = self.query_one("#status-cost", Static)
            cost_widget.update(f"Cost: ${cost:.4f}")
        except Exception:
            pass

        try:
            mode_widget = self.query_one("#status-mode", Static)
            # Shorten model name for display
            short_model = model.split("/")[-1] if "/" in model else model
            mode_widget.update(f"Model: {short_model}")
        except Exception:
            pass

        try:
            ctx_widget = self.query_one("#status-context", Static)
            if ctx_pct is not None:
                ctx_widget.update(f"Ctx: {ctx_pct:.1f}%")
            else:
                ctx_widget.update("")
        except Exception:
            pass

    def update_mode(self, mode: str) -> None:
        """Update the mode display (kept separate for non-token updates).

        This is intentionally a no-op placeholder; mode is shown via model name.
        """
        pass

    def reset(self) -> None:
        """Reset all displays to default."""
        try:
            self.query_one("#status-tokens", Static).update("Tokens: —")
            self.query_one("#status-cost", Static).update("Cost: —")
            self.query_one("#status-mode", Static).update("Model: —")
            self.query_one("#status-context", Static).update("")
        except Exception:
            pass
