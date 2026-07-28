"""Unit tests for the subagent registry and package structure."""

import pytest

from mini_opencode.agents.subagents.state import SubagentName
from mini_opencode.agents.subagents.registry import (
    SUBAGENT_SPECS,
    AGENT_DESCRIPTIONS,
    SubagentSpec,
    get_subagent_specs,
    get_agent_descriptions,
    write_plan_tool,
)


class TestSubagentName:
    """Tests for SubagentName enum."""

    def test_all_names_defined(self):
        """All expected subagent names should be defined."""
        expected = {"planner", "explore", "coder", "tester", "debugger"}
        actual = {name.value for name in SubagentName}
        assert actual == expected

    def test_enum_values_are_strings(self):
        """Enum values should be lowercase strings."""
        for name in SubagentName:
            assert isinstance(name.value, str)
            assert name.value == name.value.lower()


class TestSubagentSpec:
    """Tests for SubagentSpec dataclass."""

    def test_spec_is_frozen(self):
        """SubagentSpec should be immutable (frozen dataclass)."""
        spec = SubagentSpec(
            name=SubagentName.CODER,
            graph_name="test_graph",
            tools=[],
            prompt_template="test_template",
            description="Test spec",
        )
        with pytest.raises(Exception):  # FrozenInstanceError
            spec.name = SubagentName.PLANNER  # type: ignore

    def test_spec_defaults(self):
        """Default values should be set correctly."""
        spec = SubagentSpec(
            name=SubagentName.CODER,
            graph_name="test",
        )
        assert spec.tools == []
        assert spec.prompt_template == ""
        assert spec.description == ""
        assert spec.recursion_limit == 50


class TestRegistry:
    """Tests for the subagent registry."""

    def test_registry_has_all_agents(self):
        """Registry should have a spec for every SubagentName."""
        for name in SubagentName:
            assert name in SUBAGENT_SPECS, f"Missing spec for {name}"

    def test_registry_size(self):
        """Registry should have exactly 5 agents."""
        assert len(SUBAGENT_SPECS) == 5

    def test_each_spec_has_tools(self):
        """Every spec should have at least one tool."""
        for name, spec in SUBAGENT_SPECS.items():
            assert len(spec.tools) > 0, f"{name} has no tools"

    def test_each_spec_has_prompt_template(self):
        """Every spec should have a prompt template."""
        for name, spec in SUBAGENT_SPECS.items():
            assert spec.prompt_template != "", f"{name} has no prompt template"

    def test_each_spec_has_description(self):
        """Every spec should have a description."""
        for name, spec in SUBAGENT_SPECS.items():
            assert spec.description != "", f"{name} has no description"

    def test_each_spec_has_graph_name(self):
        """Every spec should have a unique graph name."""
        graph_names = [spec.graph_name for spec in SUBAGENT_SPECS.values()]
        assert len(graph_names) == len(set(graph_names)), "Duplicate graph names"

    def test_planner_has_write_plan_tool(self):
        """Planner subagent should have the write_plan_tool."""
        planner_spec = SUBAGENT_SPECS[SubagentName.PLANNER]
        tool_names = [t.name for t in planner_spec.tools]
        assert "write_plan" in tool_names

    def test_coder_has_write_and_edit(self):
        """Coder subagent should have write and edit tools."""
        coder_spec = SUBAGENT_SPECS[SubagentName.CODER]
        tool_names = [t.name for t in coder_spec.tools]
        assert "write" in tool_names
        assert "edit" in tool_names

    def test_explore_is_readonly(self):
        """Explore subagent should NOT have write/edit tools."""
        explore_spec = SUBAGENT_SPECS[SubagentName.EXPLORE]
        tool_names = [t.name for t in explore_spec.tools]
        assert "write" not in tool_names
        assert "edit" not in tool_names

    def test_factory_returns_fresh_dict(self):
        """get_subagent_specs() should return a new dict each time."""
        specs1 = get_subagent_specs()
        specs2 = get_subagent_specs()
        assert specs1 is not specs2
        assert specs1 == specs2


class TestAgentDescriptions:
    """Tests for agent descriptions."""

    def test_descriptions_has_all_agents(self):
        """AGENT_DESCRIPTIONS should have an entry for each agent."""
        for name in SubagentName:
            assert name.value in AGENT_DESCRIPTIONS

    def test_descriptions_are_strings(self):
        """All descriptions should be non-empty strings."""
        for name, desc in AGENT_DESCRIPTIONS.items():
            assert isinstance(desc, str)
            assert len(desc) > 0, f"{name} has empty description"

    def test_get_agent_descriptions_returns_fresh(self):
        """get_agent_descriptions() should return a new dict each time."""
        d1 = get_agent_descriptions()
        d2 = get_agent_descriptions()
        assert d1 is not d2
        assert d1 == d2


class TestWritePlanTool:
    """Tests for write_plan_tool."""

    def test_tool_name(self):
        """Tool should have correct name."""
        assert write_plan_tool.name == "write_plan"

    def test_tool_has_description(self):
        """Tool should have a non-empty description."""
        assert write_plan_tool.description
        assert "plan" in write_plan_tool.description.lower()


class TestPackageImports:
    """Tests for the subagents package public API."""

    def test_import_from_package(self):
        """All public symbols should be importable from the package."""
        from mini_opencode.agents.subagents import (
            SubagentsWorkflowRunner,
            build_subagents_workflow,
            create_subagent_tools,
            create_dispatch_tools,
            create_subagents_for_debug,
            SubagentName,
            SubagentsState,
            SubagentSpec,
            SUBAGENT_SPECS,
        )
        # Verify they are not None
        assert SubagentsWorkflowRunner is not None
        assert build_subagents_workflow is not None
        assert create_subagent_tools is not None
        assert create_dispatch_tools is not None
        assert SubagentName is not None

    def test_backward_compat_shim(self):
        """Old import path should still work via shim."""
        from mini_opencode.agents.subagents_workflow import (
            SubagentsWorkflowRunner,
            build_subagents_workflow,
            SubagentName,
        )
        assert SubagentsWorkflowRunner is not None
        assert build_subagents_workflow is not None
        assert SubagentName is not None

    def test_top_level_agents_imports(self):
        """Top-level agents package should export key symbols."""
        from mini_opencode.agents import (
            SubagentsWorkflowRunner,
            create_coding_agent,
            SubagentName,
            build_subagents_workflow,
        )
        assert SubagentsWorkflowRunner is not None
        assert create_coding_agent is not None


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
