"""Skill domain data model — the authoritative definition.

Migrated from ``skills/types.py``.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Skill:
    """Represents a mini-OpenCode skill.

    Attributes:
        name: The name of the skill.
        description: A description of what the skill does.
        license: The license for the skill.
        path: The absolute path to the skill directory.
        version: Semantic version string (e.g. "1.0.0"). Empty string if unset.
        dependencies: List of other skill names required by this skill.
    """

    name: str
    description: str
    license: str
    path: str
    version: str = ""
    dependencies: list[str] = field(default_factory=list)

    def format_info(self) -> str:
        """Return a human-readable summary of this skill."""
        lines = [f"  {self.name}" + (f"  v{self.version}" if self.version else "")]
        if self.description:
            lines.append(f"    {self.description}")
        if self.dependencies:
            lines.append(f"    deps: {', '.join(self.dependencies)}")
        if self.license:
            lines.append(f"    license: {self.license}")
        return "\n".join(lines)
