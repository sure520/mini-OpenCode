"""Skill dependency validation and conflict detection.

Validates skill dependencies after loading, detecting missing requirements
and circular dependency chains.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from mini_opencode.models.skill import Skill


@dataclass
class DependencyReport:
    """Result of dependency validation."""

    valid: bool = True
    missing: dict[str, list[str]] = field(default_factory=dict)  # skill -> [missing deps]
    circular: list[list[str]] = field(default_factory=list)  # cycles found
    loaded: list[str] = field(default_factory=list)  # all loaded skill names

    def format_report(self) -> str:
        """Format as a human-readable report."""
        if self.valid:
            count = len(self.loaded)
            return f"All {count} skill(s) loaded, no dependency issues."

        lines: list[str] = ["Skill dependency issues found:"]
        if self.missing:
            lines.append("  Missing dependencies:")
            for skill, deps in self.missing.items():
                lines.append(f"    {skill} requires: {', '.join(deps)}")
        if self.circular:
            lines.append("  Circular dependencies:")
            for cycle in self.circular:
                lines.append(f"    {' -> '.join(cycle)}")
        return "\n".join(lines)


def validate_skills(skills: list[Skill]) -> DependencyReport:
    """Validate dependencies among a set of loaded skills.

    Args:
        skills: List of loaded Skill objects.

    Returns:
        A DependencyReport indicating any issues found.
    """
    report = DependencyReport(loaded=[s.name for s in skills])
    skill_map: dict[str, Skill] = {s.name: s for s in skills}

    # Check for missing dependencies
    for skill in skills:
        missing_deps: list[str] = []
        for dep_name in skill.dependencies:
            if dep_name not in skill_map:
                missing_deps.append(dep_name)
        if missing_deps:
            report.missing[skill.name] = missing_deps

    # Check for circular dependencies using DFS
    cycles = _detect_cycles(skill_map)
    if cycles:
        report.circular = cycles

    report.valid = not report.missing and not report.circular
    return report


def _detect_cycles(skill_map: dict[str, Skill]) -> list[list[str]]:
    """Detect circular dependency chains using DFS.

    Returns:
        List of cycles found, each cycle is a list of skill names.
    """
    cycles: list[list[str]] = []
    visited: set[str] = set()
    in_stack: set[str] = set()
    path: list[str] = []

    def dfs(name: str) -> None:
        if name in in_stack:
            # Found a cycle: extract it
            cycle_start = path.index(name)
            cycles.append(path[cycle_start:] + [name])
            return
        if name in visited:
            return

        visited.add(name)
        in_stack.add(name)
        path.append(name)

        skill = skill_map.get(name)
        if skill:
            for dep in skill.dependencies:
                if dep in skill_map:  # Only follow edges to loaded skills
                    dfs(dep)

        path.pop()
        in_stack.remove(name)

    for name in skill_map:
        if name not in visited:
            dfs(name)

    return cycles


def get_load_order(skills: list[Skill]) -> list[str]:
    """Return a topological load order for skills (dependencies first).

    Args:
        skills: List of loaded Skill objects.

    Returns:
        List of skill names in load order. Skills with no dependencies come first.
    """
    skill_map: dict[str, Skill] = {s.name: s for s in skills}
    visited: set[str] = set()
    order: list[str] = []

    def visit(name: str) -> None:
        if name in visited:
            return
        visited.add(name)
        skill = skill_map.get(name)
        if skill:
            for dep in skill.dependencies:
                if dep in skill_map:
                    visit(dep)
        order.append(name)

    for name in skill_map:
        visit(name)

    return order
