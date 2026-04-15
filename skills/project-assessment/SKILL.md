---
name: project-assessment
description: >
  Systematically evaluate whether an AI agent project meets engineering standards
  or is just a toy/demo project. Use when users want to assess their agent project
  quality, identify engineering gaps, get improvement recommendations, or validate
  project readiness for production or job applications. Triggers include:
  "evaluate my project", "is my agent a toy project", "assess project quality",
  "check engineering standards", "project readiness review", "agent evaluation",
  "how to improve my agent project".
license: MIT
---

# Project Assessment Skill

Evaluate AI agent projects against engineering standards to identify toy/demo characteristics and provide actionable improvement guidance.

## When to Use

- User wants to evaluate their agent project's engineering maturity
- User asks if their project is "just a toy" or demo-level
- User needs systematic assessment before job applications or product launches
- User wants improvement roadmap from demo to production-grade
- User requests validation of specific engineering practices

## Assessment Framework

The assessment follows a 4-tier framework extracted from industry best practices:

### Tier 1: Toy Project Detection (8 indicators)
Check if project exhibits toy characteristics. **3+ hits = demo, not engineering project.**

1. **Refused retrieval** - When did agent last refuse to retrieve? Can't say = hardcoded
2. **True memory** - Does agent remember user preferences from last week? Can't say = no real memory
3. **Evaluation system** - Can you quantify improvement over baseline? Can't say = no metrics
4. **Single agent** - Fold system prompt, only 1 agent left = does everything
5. **Text-only** - User sends screenshot, flow breaks = pure text system
6. **Hardcoded flow** - Agent last changed plan due to intermediate results? Can't say = rigid pipeline
7. **Empty harness** - Tool calls failed and agent recovered itself? No = harness is empty
8. **No self-healing** - System can't adapt to failures automatically

### Tier 2: Must-Have Requirements (all 3 required before submission)

1. **Autonomous retrieval decisions** - LLM decides if/what/whether retrieval is needed, not hardcoded "query on every request"
2. **Clear retrieval strategy** - Can explain WHY GraphRAG vs dynamic routing vs other approaches
3. **MCP tool security governance** - Least privilege, high-risk operation blocking, call auditing

### Tier 3: Advanced Features (at least 2 must be implemented)

1. **Multimodal input** - Whisper voice + VLM image + Multimodal RAG
2. **Tiered memory** - Long-term (preferences) + short-term (context) + summary compression
3. **Planner-Executor separation** - Planner decomposes goals, Executor executes, Critic validates
4. **Skill modularization** - Dynamic loadable pluggable architecture, not all features in system prompt
5. **Human-in-the-Loop** - Risk-graded strategy for high-risk operations (delete, email, external API)
6. **Context security** - Prompt injection defense, policy gate, schema validation, data desensitization

### Tier 4: Expert Features (at least 1 for competitive advantage)

1. **Evaluation system** - Tool call success rate, retrieval hit rate, task completion rate, quantified metrics
2. **Harness engineering** - Convert bugs to system constraints, update rule files, tool validation, tighten sandbox
3. **Model routing** - Small model for simple intents, large model for complex reasoning, deterministic rules for validation
4. **Vibe Coding boundaries** - Clear articulation of AI-assisted vs manual control points

## Assessment Process

Follow these steps systematically:

### Step 1: Project Structure Analysis

1. Locate and read project configuration files (config.yaml, pyproject.toml, package.json)
2. Identify agent architecture (single vs multi-agent, workflow patterns)
3. Check memory system implementation (short-term, long-term, tiered)
4. Review tool system (MCP integration, security measures, sandbox)
5. Examine retrieval mechanisms (RAG implementation, decision logic)
6. Look for evaluation/test frameworks and metrics

### Step 2: Toy Feature Checklist

Run through all 8 toy indicators from `references/assessment-checklist.md` section "Toy Detection Checklist". For each indicator:
- Ask specific diagnostic questions
- Check codebase for evidence
- Score as "PASS" (engineering), "FAIL" (toy), or "UNCLEAR" (needs more info)

**Critical: If 3+ FAIL = project is demo-level. Must address before proceeding.**

### Step 3: Must-Have Validation

Validate all 3 Tier 2 requirements from `references/assessment-checklist.md` section "Must-Have Requirements":
- Autonomous retrieval: Check if retrieval is conditional or hardcoded
- Strategy clarity: Verify design documentation or code comments explain choices
- MCP security: Look for permission controls, audit logs, risk classifications

**All 3 must PASS before project is submission-ready.**

### Step 4: Advanced Features Assessment

Evaluate Tier 3 features from `references/assessment-checklist.md` section "Advanced Features". Score each as implemented/partial/not-implemented.

**Target: At least 2 fully implemented.**

### Step 5: Expert Features Review

Check Tier 4 features from `references/assessment-checklist.md` section "Expert Features".

**Target: At least 1 deeply implemented with concrete examples.**

### Step 6: Generate Assessment Report

Create structured report with:
1. **Overall Rating**: Toy/Demo/Engineering/Production
2. **Critical Issues**: All FAIL items from Tier 1
3. **Blockers**: Any Tier 2 requirements not met
4. **Strengths**: Implemented Tier 3/4 features
5. **Improvement Roadmap**: Prioritized action items with implementation guidance
6. **Readiness Score**: Percentage of requirements met

## Improvement Guidance

When issues are found, provide specific guidance:

### For Toy Projects (3+ Tier 1 failures)

1. **Prioritize critical gaps**: Address Tier 1 failures first
2. **Implement must-haves**: Complete all Tier 2 requirements
3. **Select 2 advanced features**: Choose based on project domain and user goals
4. **Add 1 expert feature**: Focus on evaluation system or harness engineering

Use `references/improvement-guide.md` for detailed implementation patterns.

### For Demo Projects (1-2 Tier 1 failures)

1. **Fix remaining toy indicators**
2. **Validate all Tier 2 requirements**
3. **Strengthen Tier 3 implementations**

### For Engineering Projects (0 Tier 1 failures, all Tier 2)

1. **Optimize Tier 3 features**
2. **Add Tier 4 differentiation**
3. **Build evaluation metrics**

## Key Resources

- **Assessment Checklist**: `references/assessment-checklist.md` - Detailed diagnostic questions and scoring criteria for all tiers
- **Improvement Guide**: `references/improvement-guide.md` - Implementation patterns, code examples, and best practices
- **Validation Script**: `scripts/validate_project.py` - Automated project structure and configuration validator

## Usage Example

When user asks: "评估一下我的 agent 项目是不是 toy project"

1. Run Step 1: Analyze project structure
2. Execute Step 2-5: Systematic assessment using checklist
3. Generate report with specific findings
4. If issues found, reference improvement guide for solutions
5. Provide prioritized roadmap

Remember: **Interviewers fear hearing "I used XXX framework, called XXX API". They want to hear "I encountered XXX problem, so I designed it this way, trade-offs were XXX".**
