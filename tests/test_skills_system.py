"""Tests for Skill model, parser, and dependency checker."""

from __future__ import annotations

from pathlib import Path

import yaml

from mini_opencode.models.skill import Skill
from mini_opencode.skills.dependency_checker import (
    DependencyReport,
    get_load_order,
    validate_skills,
)
from mini_opencode.skills.parser import _parse_dependencies, parse_skill


# ==================== Skill Model ====================


class TestSkillModel:
    def test_default_fields(self):
        s = Skill(name="s", description="d", license="", path="/p")
        assert s.version == ""
        assert s.dependencies == []

    def test_with_version_and_deps(self):
        s = Skill(
            name="s",
            description="d",
            license="MIT",
            path="/p",
            version="1.2.3",
            dependencies=["a", "b"],
        )
        assert s.version == "1.2.3"
        assert s.dependencies == ["a", "b"]

    def test_format_info_basic(self):
        s = Skill(name="my-skill", description="A cool skill", license="", path="/p")
        info = s.format_info()
        assert "my-skill" in info
        assert "A cool skill" in info

    def test_format_info_with_version(self):
        s = Skill(name="s", description="", license="", path="/p", version="2.0.0")
        info = s.format_info()
        assert "v2.0.0" in info

    def test_format_info_with_deps(self):
        s = Skill(
            name="s", description="", license="", path="/p", dependencies=["dep1"]
        )
        info = s.format_info()
        assert "dep1" in info

    def test_format_info_with_license(self):
        s = Skill(name="s", description="", license="Apache-2.0", path="/p")
        info = s.format_info()
        assert "Apache-2.0" in info

    def test_dependencies_isolated(self):
        """Each instance has its own dependencies list."""
        s1 = Skill(name="a", description="", license="", path="/p")
        s2 = Skill(name="b", description="", license="", path="/p")
        s1.dependencies.append("x")
        assert s2.dependencies == []


# ==================== Parser ====================


class TestParser:
    def _write_skill(self, tmpdir: Path, frontmatter: dict) -> Path:
        skill_dir = tmpdir / "test-skill"
        skill_dir.mkdir(exist_ok=True)
        yaml_block = yaml.dump(frontmatter, default_flow_style=False)
        content = f"---\n{yaml_block}---\n\n# Test Skill\n"
        (skill_dir / "SKILL.md").write_text(content, encoding="utf-8")
        return skill_dir

    def test_parse_basic(self, tmp_path: Path):
        skill_dir = self._write_skill(tmp_path, {"name": "test", "description": "d"})
        skill = parse_skill(skill_dir)
        assert skill is not None
        assert skill.name == "test"
        assert skill.version == ""
        assert skill.dependencies == []

    def test_parse_with_version(self, tmp_path: Path):
        skill_dir = self._write_skill(
            tmp_path, {"name": "test", "description": "d", "version": "1.0.0"}
        )
        skill = parse_skill(skill_dir)
        assert skill is not None
        assert skill.version == "1.0.0"

    def test_parse_with_dependencies(self, tmp_path: Path):
        skill_dir = self._write_skill(
            tmp_path,
            {"name": "test", "description": "d", "dependencies": ["skill-a", "skill-b"]},
        )
        skill = parse_skill(skill_dir)
        assert skill is not None
        assert skill.dependencies == ["skill-a", "skill-b"]

    def test_parse_missing_skill_md(self, tmp_path: Path):
        skill_dir = tmp_path / "empty"
        skill_dir.mkdir()
        assert parse_skill(skill_dir) is None

    def test_parse_no_frontmatter(self, tmp_path: Path):
        skill_dir = tmp_path / "no-fm"
        skill_dir.mkdir()
        (skill_dir / "SKILL.md").write_text("# No frontmatter", encoding="utf-8")
        assert parse_skill(skill_dir) is None


class TestParseDependencies:
    def test_simple_strings(self):
        assert _parse_dependencies(["a", "b"]) == ["a", "b"]

    def test_versioned_specs(self):
        result = _parse_dependencies(["skill-a>=1.0", "skill-b==2.0"])
        assert result == ["skill-a", "skill-b"]

    def test_dict_form(self):
        result = _parse_dependencies([{"name": "skill-x", "version": ">=1.0"}])
        assert result == ["skill-x"]

    def test_empty_list(self):
        assert _parse_dependencies([]) == []


# ==================== Dependency Checker ====================


class TestDependencyChecker:
    def test_valid_no_deps(self):
        skills = [Skill("a", "", "", "/p"), Skill("b", "", "", "/p")]
        report = validate_skills(skills)
        assert report.valid is True
        assert report.loaded == ["a", "b"]

    def test_valid_with_deps(self):
        skills = [
            Skill("a", "", "", "/p", dependencies=["b"]),
            Skill("b", "", "", "/p"),
        ]
        report = validate_skills(skills)
        assert report.valid is True

    def test_missing_dependency(self):
        skills = [Skill("a", "", "", "/p", dependencies=["missing"])]
        report = validate_skills(skills)
        assert report.valid is False
        assert "a" in report.missing
        assert "missing" in report.missing["a"]

    def test_circular_dependency(self):
        skills = [
            Skill("a", "", "", "/p", dependencies=["b"]),
            Skill("b", "", "", "/p", dependencies=["a"]),
        ]
        report = validate_skills(skills)
        assert report.valid is False
        assert len(report.circular) > 0

    def test_format_report_valid(self):
        report = DependencyReport(valid=True, loaded=["a", "b"])
        assert "2 skill(s)" in report.format_report()

    def test_format_report_missing(self):
        report = DependencyReport(
            valid=False, loaded=["a"], missing={"a": ["b"]}
        )
        text = report.format_report()
        assert "Missing" in text
        assert "a requires: b" in text


class TestLoadOrder:
    def test_simple_chain(self):
        skills = [
            Skill("a", "", "", "/p", dependencies=["b"]),
            Skill("b", "", "", "/p", dependencies=["c"]),
            Skill("c", "", "", "/p"),
        ]
        order = get_load_order(skills)
        assert order.index("c") < order.index("b")
        assert order.index("b") < order.index("a")

    def test_independent_skills(self):
        skills = [Skill("x", "", "", "/p"), Skill("y", "", "", "/p")]
        order = get_load_order(skills)
        assert set(order) == {"x", "y"}

    def test_missing_dep_still_orders(self):
        """Skills with missing deps are still included in order."""
        skills = [Skill("a", "", "", "/p", dependencies=["missing"])]
        order = get_load_order(skills)
        assert order == ["a"]
