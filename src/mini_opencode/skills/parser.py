from __future__ import annotations

from pathlib import Path

import yaml

from .types import Skill


def parse_skill(skill_dir: Path) -> Skill | None:
    """Parse a SKILL.md file in the given directory.

    Args:
        skill_dir: The directory containing the skill.

    Returns:
        A Skill object if SKILL.md exists and is valid, None otherwise.
    """
    skill_file = skill_dir / "SKILL.md"
    if not skill_file.exists():
        return None

    try:
        content = skill_file.read_text(encoding="utf-8")
        if not content.startswith("---"):
            return None

        parts = content.split("---", 2)
        if len(parts) < 3:
            return None

        metadata = yaml.safe_load(parts[1])
        if not metadata:
            return None

        # Parse dependencies: support both simple list and versioned specs
        raw_deps = metadata.get("dependencies") or []
        dependencies = _parse_dependencies(raw_deps)

        return Skill(
            name=metadata.get("name", ""),
            description=metadata.get("description", ""),
            license=metadata.get("license", ""),
            path=str(skill_dir.absolute()),
            version=str(metadata.get("version", "")),
            dependencies=dependencies,
        )
    except Exception:
        return None


def _parse_dependencies(raw_deps: list) -> list[str]:
    """Normalize dependency specifications into skill names.

    Supports:
      - Simple string: "other-skill"
      - Versioned spec: "other-skill>=1.0"

    Returns a list of skill name strings.
    """
    result: list[str] = []
    for dep in raw_deps:
        if isinstance(dep, str):
            # Strip version constraint: "skill>=1.0" -> "skill"
            name = dep.split(">=")[0].split("==")[0].split("<")[0].split(">")[0].strip()
            if name:
                result.append(name)
        elif isinstance(dep, dict):
            # Support dict form: {name: "other-skill", version: ">=1.0"}
            name = dep.get("name", "")
            if name:
                result.append(str(name))
    return result
