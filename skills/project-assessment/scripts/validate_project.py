#!/usr/bin/env python3
"""
Project Assessment Validator

Automated script to validate project structure and configuration
for AI agent projects against engineering standards.

Usage:
    python validate_project.py <project_path>
"""

import json
import sys
from pathlib import Path
from typing import Any

import yaml


class ProjectValidator:
    """Validate project structure and configuration for assessment."""
    
    def __init__(self, project_path: Path):
        self.project_path = project_path
        self.findings = {
            "tier1_toy_indicators": {},
            "tier2_must_haves": {},
            "tier3_advanced": {},
            "tier4_expert": {},
            "overall_score": 0.0
        }
    
    def validate_all(self) -> dict:
        """Run all validation checks."""
        print(f"🔍 Validating project: {self.project_path}")
        print("=" * 60)
        
        # Tier 1: Toy Detection
        print("\n📊 Tier 1: Toy Project Detection")
        self._check_tier1_toy_indicators()
        
        # Tier 2: Must-Haves
        print("\n✅ Tier 2: Must-Have Requirements")
        self._check_tier2_must_haves()
        
        # Tier 3: Advanced Features
        print("\n🚀 Tier 3: Advanced Features")
        self._check_tier3_advanced()
        
        # Tier 4: Expert Features
        print("\n🎯 Tier 4: Expert Features")
        self._check_tier4_expert()
        
        # Calculate overall score
        self._calculate_score()
        
        return self.findings
    
    def _check_tier1_toy_indicators(self):
        """Check for toy project characteristics."""
        
        # 1. Refused Retrieval
        self.findings["tier1_toy_indicators"]["refused_retrieval"] = \
            self._check_retrieval_logic()
        
        # 2. True Memory
        self.findings["tier1_toy_indicators"]["true_memory"] = \
            self._check_memory_system()
        
        # 3. Evaluation System
        self.findings["tier1_toy_indicators"]["evaluation_system"] = \
            self._check_evaluation_framework()
        
        # 4. Single Agent
        self.findings["tier1_toy_indicators"]["multi_agent"] = \
            self._check_agent_architecture()
        
        # 5. Multimodal Input
        self.findings["tier1_toy_indicators"]["multimodal"] = \
            self._check_multimodal_support()
        
        # 6. Dynamic Flow
        self.findings["tier1_toy_indicators"]["dynamic_flow"] = \
            self._check_workflow_adaptation()
        
        # 7. Tool Recovery
        self.findings["tier1_toy_indicators"]["tool_recovery"] = \
            self._check_tool_error_handling()
        
        # 8. Self-Healing
        self.findings["tier1_toy_indicators"]["self_healing"] = \
            self._check_self_healing()
        
        # Print results
        for indicator, result in self.findings["tier1_toy_indicators"].items():
            status = "✅ PASS" if result["pass"] else "❌ FAIL"
            print(f"  {status} - {indicator}: {result['message']}")
    
    def _check_tier2_must_haves(self):
        """Check must-have requirements."""
        
        # 1. Autonomous Retrieval
        self.findings["tier2_must_haves"]["autonomous_retrieval"] = \
            self._check_autonomous_retrieval()
        
        # 2. Clear Strategy
        self.findings["tier2_must_haves"]["retrieval_strategy"] = \
            self._check_retrieval_strategy()
        
        # 3. MCP Security
        self.findings["tier2_must_haves"]["mcp_security"] = \
            self._check_mcp_security()
        
        # Print results
        for requirement, result in self.findings["tier2_must_haves"].items():
            status = "✅ PASS" if result["pass"] else "❌ FAIL"
            print(f"  {status} - {requirement}: {result['message']}")
    
    def _check_tier3_advanced(self):
        """Check advanced features."""
        
        features = [
            ("multimodal_input", self._check_multimodal_implementation),
            ("tiered_memory", self._check_tiered_memory_impl),
            ("planner_executor", self._check_planner_executor),
            ("skill_modularization", self._check_skill_system),
            ("human_in_loop", self._check_hitl),
            ("context_security", self._check_context_security),
        ]
        
        for feature_name, check_func in features:
            result = check_func()
            self.findings["tier3_advanced"][feature_name] = result
            status = "✅" if result["implemented"] else "❌"
            print(f"  {status} - {feature_name}: {result['message']}")
    
    def _check_tier4_expert(self):
        """Check expert features."""
        
        features = [
            ("evaluation_metrics", self._check_evaluation_metrics),
            ("harness_engineering", self._check_harness),
            ("model_routing", self._check_model_routing),
            ("vibe_coding_boundaries", self._check_vibe_boundaries),
        ]
        
        for feature_name, check_func in features:
            result = check_func()
            self.findings["tier4_expert"][feature_name] = result
            status = "✅" if result["implemented"] else "❌"
            print(f"  {status} - {feature_name}: {result['message']}")
    
    def _calculate_score(self):
        """Calculate overall readiness score."""
        
        # Tier 1: 30% (8 indicators)
        tier1_pass = sum(1 for v in self.findings["tier1_toy_indicators"].values() if v["pass"])
        tier1_score = (tier1_pass / 8) * 30
        
        # Tier 2: 30% (3 requirements)
        tier2_pass = sum(1 for v in self.findings["tier2_must_haves"].values() if v["pass"])
        tier2_score = (tier2_pass / 3) * 30
        
        # Tier 3: 25% (6 features)
        tier3_impl = sum(1 for v in self.findings["tier3_advanced"].values() if v["implemented"])
        tier3_score = (tier3_impl / 6) * 25
        
        # Tier 4: 15% (4 features)
        tier4_impl = sum(1 for v in self.findings["tier4_expert"].values() if v["implemented"])
        tier4_score = (tier4_impl / 4) * 15
        
        self.findings["overall_score"] = tier1_score + tier2_score + tier3_score + tier4_score
        
        # Determine rating
        toy_fails = sum(1 for v in self.findings["tier1_toy_indicators"].values() if not v["pass"])
        if toy_fails >= 3:
            rating = "TOY PROJECT"
        elif toy_fails >= 1:
            rating = "DEMO PROJECT"
        elif tier2_pass == 3 and tier3_impl >= 2:
            if tier4_impl >= 1:
                rating = "PRODUCTION PROJECT"
            else:
                rating = "ENGINEERING PROJECT"
        else:
            rating = "DEMO PROJECT"
        
        self.findings["rating"] = rating
        
        print("\n" + "=" * 60)
        print(f"📈 Overall Score: {self.findings['overall_score']:.1f}%")
        print(f"🏷️  Rating: {rating}")
        print("=" * 60)
    
    # === Tier 1 Check Methods ===
    
    def _check_retrieval_logic(self) -> dict:
        """Check if retrieval has conditional logic."""
        # Search for retrieval decision patterns
        agent_files = list(self.project_path.rglob("*agent*.py"))
        workflow_files = list(self.project_path.rglob("*workflow*.py"))
        
        for file in agent_files + workflow_files:
            try:
                content = file.read_text(encoding='utf-8')
            except UnicodeDecodeError:
                continue
            if "should_retrieve" in content or "need_retrieval" in content:
                return {
                    "pass": True,
                    "message": f"Conditional retrieval logic found in {file.name}"
                }
        
        return {
            "pass": False,
            "message": "No conditional retrieval logic detected"
        }
    
    def _check_memory_system(self) -> dict:
        """Check for persistent memory system."""
        memory_files = list(self.project_path.rglob("*memory*.py"))
        
        for file in memory_files:
            try:
                content = file.read_text(encoding='utf-8')
            except UnicodeDecodeError:
                continue
            # Look for vector store or persistent storage
            if any(term in content for term in ["vector_store", "VectorStore", "mem0", "chromadb"]):
                return {
                    "pass": True,
                    "message": f"Persistent memory system found in {file.name}"
                }
        
        return {
            "pass": False,
            "message": "No persistent memory system detected"
        }
    
    def _check_evaluation_framework(self) -> dict:
        """Check for evaluation/test framework."""
        test_files = list((self.project_path / "tests").rglob("*.py"))
        eval_files = list(self.project_path.rglob("*eval*.py"))
        
        if test_files or eval_files:
            return {
                "pass": True,
                "message": f"Found {len(test_files)} test files, {len(eval_files)} eval files"
            }
        
        return {
            "pass": False,
            "message": "No evaluation framework detected"
        }
    
    def _check_agent_architecture(self) -> dict:
        """Check for multi-agent architecture."""
        agent_files = list(self.project_path.rglob("*agent*.py"))
        
        agent_count = 0
        for file in agent_files:
            try:
                content = file.read_text(encoding='utf-8')
            except UnicodeDecodeError:
                continue
            if "create_agent" in content or "Agent(" in content:
                agent_count += 1
        
        if agent_count >= 2:
            return {
                "pass": True,
                "message": f"Multi-agent architecture detected ({agent_count} agents)"
            }
        
        return {
            "pass": False,
            "message": "Single agent architecture detected"
        }
    
    def _check_multimodal_support(self) -> dict:
        """Check for multimodal capabilities."""
        config_files = list(self.project_path.rglob("config.*"))
        
        for file in config_files:
            try:
                content = file.read_text(encoding='utf-8')
            except UnicodeDecodeError:
                continue
            if any(term in content for term in ["vision", "whisper", "audio", "image"]):
                return {
                    "pass": True,
                    "message": f"Multimodal support detected in {file.name}"
                }
        
        return {
            "pass": False,
            "message": "No multimodal support detected"
        }
    
    def _check_workflow_adaptation(self) -> dict:
        """Check for conditional workflow logic."""
        workflow_files = list(self.project_path.rglob("*workflow*.py"))
        
        for file in workflow_files:
            try:
                content = file.read_text(encoding='utf-8')
            except UnicodeDecodeError:
                continue
            if "conditional_edges" in content or "if " in content:
                return {
                    "pass": True,
                    "message": f"Conditional workflow logic found in {file.name}"
                }
        
        return {
            "pass": False,
            "message": "No dynamic workflow adaptation detected"
        }
    
    def _check_tool_error_handling(self) -> dict:
        """Check for tool error handling and recovery."""
        tool_files = list(self.project_path.rglob("*tool*.py"))
        
        for file in tool_files:
            try:
                content = file.read_text(encoding='utf-8')
            except UnicodeDecodeError:
                continue
            if "try:" in content and "except" in content and "retry" in content:
                return {
                    "pass": True,
                    "message": f"Tool error handling with retry found in {file.name}"
                }
        
        return {
            "pass": False,
            "message": "No tool recovery mechanism detected"
        }
    
    def _check_self_healing(self) -> dict:
        """Check for self-healing capabilities."""
        # Look for feedback loops and learning mechanisms
        agent_files = list(self.project_path.rglob("*agent*.py"))
        
        for file in agent_files:
            try:
                content = file.read_text(encoding='utf-8')
            except UnicodeDecodeError:
                continue
            if "feedback" in content and ("update" in content or "learn" in content):
                return {
                    "pass": True,
                    "message": f"Self-healing/learning mechanism found in {file.name}"
                }
        
        return {
            "pass": False,
            "message": "No self-healing mechanism detected"
        }
    
    # === Tier 2 Check Methods ===
    
    def _check_autonomous_retrieval(self) -> dict:
        """Check for autonomous retrieval decisions."""
        agent_files = list(self.project_path.rglob("*agent*.py"))
        
        for file in agent_files:
            try:
                content = file.read_text(encoding='utf-8')
            except UnicodeDecodeError:
                continue
            # Look for decision-making before retrieval
            if ("decision" in content and "retrieve" in content) or \
               ("should_retrieve" in content):
                return {
                    "pass": True,
                    "message": f"Autonomous retrieval decision logic found"
                }
        
        return {
            "pass": False,
            "message": "No autonomous retrieval decision logic detected"
        }
    
    def _check_retrieval_strategy(self) -> dict:
        """Check for documented retrieval strategy."""
        # Look for design docs or ADRs
        docs_dirs = list(self.project_path.rglob("docs"))
        
        for docs_dir in docs_dirs:
            for file in docs_dir.rglob("*.md"):
                try:
                    content = file.read_text(encoding='utf-8')
                except UnicodeDecodeError:
                    continue
                if any(term in content.lower() for term in 
                      ["graphrag", "retrieval strategy", "vector search", "rag"]):
                    return {
                        "pass": True,
                        "message": f"Retrieval strategy documented in {file.name}"
                    }
        
        return {
            "pass": False,
            "message": "No retrieval strategy documentation found"
        }
    
    def _check_mcp_security(self) -> dict:
        """Check for MCP security governance."""
        mcp_files = list(self.project_path.rglob("*mcp*.py"))
        config_files = list(self.project_path.rglob("config.*"))
        
        # Check for permission controls
        for file in mcp_files + config_files:
            if not file.exists():
                continue
            try:
                content = file.read_text(encoding='utf-8')
            except UnicodeDecodeError:
                continue
            if any(term in content for term in 
                  ["permission", "allowlist", "blocklist", "audit", "security"]):
                return {
                    "pass": True,
                    "message": f"MCP security controls found in {file.name}"
                }
        
        return {
            "pass": False,
            "message": "No MCP security governance detected"
        }
    
    # === Tier 3 Check Methods ===
    
    def _check_multimodal_implementation(self) -> dict:
        """Check multimodal implementation."""
        # Reuse Tier 1 check but with more detail
        result = self._check_multimodal_support()
        return {
            "implemented": result["pass"],
            "message": result["message"]
        }
    
    def _check_tiered_memory_impl(self) -> dict:
        """Check for tiered memory implementation."""
        memory_files = list(self.project_path.rglob("*memory*.py"))
        
        for file in memory_files:
            try:
                content = file.read_text(encoding='utf-8')
            except UnicodeDecodeError:
                continue
            # Look for multiple memory tiers
            tier_count = 0
            if "short" in content.lower():
                tier_count += 1
            if "long" in content.lower():
                tier_count += 1
            if "working" in content.lower():
                tier_count += 1
            
            if tier_count >= 2:
                return {
                    "implemented": True,
                    "message": f"Tiered memory with {tier_count} tiers found"
                }
        
        return {
            "implemented": False,
            "message": "No tiered memory implementation detected"
        }
    
    def _check_planner_executor(self) -> dict:
        """Check for planner-executor pattern."""
        worker_files = list(self.project_path.rglob("*worker*.py"))
        workflow_files = list(self.project_path.rglob("*workflow*.py"))
        
        # Look for task decomposition
        for file in worker_files + workflow_files:
            try:
                content = file.read_text(encoding='utf-8')
            except UnicodeDecodeError:
                continue
            if "decompose" in content or "subtask" in content:
                return {
                    "implemented": True,
                    "message": f"Planner-executor pattern found in {file.name}"
                }
        
        return {
            "implemented": False,
            "message": "No planner-executor separation detected"
        }
    
    def _check_skill_system(self) -> dict:
        """Check for skill modularization."""
        skill_dirs = list(self.project_path.rglob("skills"))
        
        if skill_dirs:
            skill_files = list(skill_dirs[0].rglob("SKILL.md"))
            return {
                "implemented": len(skill_files) > 0,
                "message": f"Skill system with {len(skill_files)} skills found"
            }
        
        return {
            "implemented": False,
            "message": "No skill system detected"
        }
    
    def _check_hitl(self) -> dict:
        """Check for human-in-the-loop."""
        # Look for approval workflows
        files = list(self.project_path.rglob("*.py"))
        
        for file in files:
            try:
                content = file.read_text(encoding='utf-8')
            except UnicodeDecodeError:
                continue
            if "approval" in content or "human" in content:
                if "risk" in content or "permission" in content:
                    return {
                        "implemented": True,
                        "message": f"Human-in-loop workflow found in {file.name}"
                    }
        
        return {
            "implemented": False,
            "message": "No HITL mechanism detected"
        }
    
    def _check_context_security(self) -> dict:
        """Check for context security measures."""
        files = list(self.project_path.rglob("*.py"))
        
        for file in files:
            try:
                content = file.read_text(encoding='utf-8')
            except UnicodeDecodeError:
                continue
            if any(term in content for term in 
                  ["injection", "sanitize", "validate", "schema"]):
                return {
                    "implemented": True,
                    "message": f"Context security measures found in {file.name}"
                }
        
        return {
            "implemented": False,
            "message": "No context security measures detected"
        }
    
    # === Tier 4 Check Methods ===
    
    def _check_evaluation_metrics(self) -> dict:
        """Check for comprehensive evaluation metrics."""
        eval_files = list(self.project_path.rglob("*eval*.py"))
        metrics_files = list(self.project_path.rglob("*metric*.py"))
        
        if eval_files or metrics_files:
            return {
                "implemented": True,
                "message": f"Found {len(eval_files)} eval files, {len(metrics_files)} metrics files"
            }
        
        return {
            "implemented": False,
            "message": "No comprehensive evaluation metrics detected"
        }
    
    def _check_harness(self) -> dict:
        """Check for harness engineering."""
        # Look for constraint management and learning
        files = list(self.project_path.rglob("*.py"))
        
        for file in files:
            try:
                content = file.read_text(encoding='utf-8')
            except UnicodeDecodeError:
                continue
            if "constraint" in content and ("update" in content or "learn" in content):
                return {
                    "implemented": True,
                    "message": f"Harness engineering found in {file.name}"
                }
        
        return {
            "implemented": False,
            "message": "No harness engineering detected"
        }
    
    def _check_model_routing(self) -> dict:
        """Check for model routing."""
        config_files = list(self.project_path.rglob("config.*"))
        
        for file in config_files:
            if not file.exists():
                continue
            try:
                content = file.read_text(encoding='utf-8')
            except UnicodeDecodeError:
                continue
            if "model" in content and ("router" in content or "route" in content):
                return {
                    "implemented": True,
                    "message": f"Model routing configuration found in {file.name}"
                }
        
        return {
            "implemented": False,
            "message": "No model routing detected"
        }
    
    def _check_vibe_boundaries(self) -> dict:
        """Check for vibe coding boundary documentation."""
        docs = list(self.project_path.rglob("*.md"))
        
        for file in docs:
            try:
                content = file.read_text(encoding='utf-8')
            except UnicodeDecodeError:
                continue
            if any(term in content.lower() for term in 
                  ["ai-assisted", "manual review", "quality gate", "boundary"]):
                return {
                    "implemented": True,
                    "message": f"Vibe coding boundaries documented in {file.name}"
                }
        
        return {
            "implemented": False,
            "message": "No vibe coding boundary documentation found"
        }


def main():
    if len(sys.argv) < 2:
        print("Usage: python validate_project.py <project_path>")
        sys.exit(1)
    
    project_path = Path(sys.argv[1])
    
    if not project_path.exists():
        print(f"Error: Project path {project_path} does not exist")
        sys.exit(1)
    
    validator = ProjectValidator(project_path)
    findings = validator.validate_all()
    
    # Generate summary report
    print("\n📋 Assessment Summary")
    print("=" * 60)
    
    toy_fails = sum(1 for v in findings["tier1_toy_indicators"].values() if not v["pass"])
    tier2_pass = sum(1 for v in findings["tier2_must_haves"].values() if v["pass"])
    tier3_impl = sum(1 for v in findings["tier3_advanced"].values() if v["implemented"])
    tier4_impl = sum(1 for v in findings["tier4_expert"].values() if v["implemented"])
    
    print(f"❌ Tier 1 Toy Indicators: {toy_fails}/8 failed")
    print(f"✅ Tier 2 Must-Haves: {tier2_pass}/3 passed")
    print(f"🚀 Tier 3 Advanced: {tier3_impl}/6 implemented")
    print(f"🎯 Tier 4 Expert: {tier4_impl}/4 implemented")
    print(f"📈 Overall Score: {findings['overall_score']:.1f}%")
    print(f"🏷️  Rating: {findings['rating']}")
    
    if toy_fails >= 3:
        print("\n⚠️  CRITICAL: This is a TOY project!")
        print("   Must fix at least 5 Tier 1 indicators before proceeding.")
    elif tier2_pass < 3:
        print(f"\n⚠️  BLOCKER: {3 - tier2_pass} must-have requirement(s) missing.")
        print("   Must complete all Tier 2 requirements before submission.")
    elif tier3_impl < 2:
        print(f"\n💡 Recommend: Implement {2 - tier3_impl} more advanced feature(s).")
    else:
        print("\n✅ Project meets engineering standards!")
        if tier4_impl == 0:
            print("💡 Consider adding 1 expert feature for competitive advantage.")


if __name__ == "__main__":
    main()
