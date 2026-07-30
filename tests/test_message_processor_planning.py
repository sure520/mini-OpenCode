"""Tests for MessageProcessor and plan_review tool (pure-logic slices)."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from mini_opencode.agents.planning.plan_manager import PlanManager
from mini_opencode.agents.planning.tools import (
    get_plan_manager,
    plan_review_tool,
    set_plan_manager,
)
from mini_opencode.services.message_processor import (
    MessageProcessingResult,
    MessageProcessor,
    get_message_processor,
    reset_message_processor,
)

_review = plan_review_tool.func


class TestMessageProcessingResult:
    def test_repr_includes_model_and_images(self) -> None:
        r = MessageProcessingResult(
            message=MagicMock(), model=MagicMock(), has_images=True, model_name="m1"
        )
        text = repr(r)
        assert "has_images=True" in text
        assert "m1" in text


class TestMessageProcessor:
    async def test_process_text_input(self) -> None:
        fake_mm = MagicMock()
        fake_mm.has_images.return_value = False

        async def fake_process(text, image_paths):
            return text

        fake_mm.process_input = fake_process
        fake_model = SimpleNamespace(model_name="deepseek-chat")

        with (
            patch(
                "mini_opencode.services.message_processor.get_multimodal_processor",
                return_value=fake_mm,
            ),
            patch(
                "mini_opencode.services.message_processor.get_model_for_request",
                return_value=fake_model,
            ),
        ):
            proc = MessageProcessor()
            result = await proc.process_input(text="hello", agent_mode="coding")

        assert result.has_images is False
        assert result.model_name == "deepseek-chat"
        assert result.message.content == "hello"

    def test_capability_info(self) -> None:
        fake_mm = MagicMock()
        fake_mm.has_images.return_value = True
        fake_mm.get_required_capability.return_value = "multimodal"
        with (
            patch(
                "mini_opencode.services.message_processor.get_multimodal_processor",
                return_value=fake_mm,
            ),
            patch(
                "mini_opencode.services.message_processor.is_gateway_enabled",
                return_value=True,
            ),
        ):
            proc = MessageProcessor()
            info = proc.get_capability_info(text="x", image_paths=["/a.png"])
        assert info["has_images"] is True
        assert info["required_capability"] == "multimodal"
        assert info["gateway_enabled"] is True

    def test_singleton(self) -> None:
        reset_message_processor()
        with patch(
            "mini_opencode.services.message_processor.get_multimodal_processor",
            return_value=MagicMock(),
        ):
            a = get_message_processor()
            b = get_message_processor()
        assert a is b
        reset_message_processor()


class TestPlanReviewTool:
    def test_review_existing_plan(self, tmp_path) -> None:
        mgr = PlanManager(tmp_path / "plans")
        plan = mgr.create_plan("Build feature", ["design", "implement", "test"])
        set_plan_manager(mgr)
        try:
            out = _review(plan_id=plan.id)
        finally:
            set_plan_manager(None)  # reset singleton
        assert "Build feature" in out
        assert "Progress:" in out
        assert "0/3 completed" in out

    def test_review_unknown_plan(self, tmp_path) -> None:
        set_plan_manager(PlanManager(tmp_path / "plans"))
        try:
            out = _review(plan_id="nonexistent")
        finally:
            set_plan_manager(None)
        assert "No plan found" in out

    def test_get_plan_manager_singleton(self) -> None:
        set_plan_manager(None)
        m1 = get_plan_manager()
        m2 = get_plan_manager()
        assert m1 is m2
        set_plan_manager(None)
