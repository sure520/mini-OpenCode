# Project Assessment Checklist

Detailed diagnostic questions and scoring criteria for systematic agent project evaluation.

## Table of Contents

1. [Toy Detection Checklist](#toy-detection-checklist)
2. [Must-Have Requirements](#must-have-requirements)
3. [Advanced Features](#advanced-features)
4. [Expert Features](#expert-features)
5. [Scoring Guidelines](#scoring-guidelines)

---

## Toy Detection Checklist

Use this checklist to identify demo-level characteristics. **3+ FAIL = toy project.**

### 1. Refused Retrieval Capability

**Question**: When did the agent last refuse to retrieve external information?

**Diagnostic Questions**:
- Is retrieval hardcoded to trigger on every user query?
- Does the LLM evaluate whether retrieval is needed before acting?
- Can the agent decide which knowledge source to query?
- Does the agent validate if retrieved information is sufficient?

**Code Checkpoints**:
- Search for retrieval/triggers in agent workflow
- Check if retrieval has conditional logic
- Look for "need_retrieval" decision points

**Scoring**:
- **PASS**: Agent autonomously decides if/when/what to retrieve with documented logic
- **FAIL**: Retrieval is hardcoded or triggered on every request without evaluation
- **UNCLEAR**: Retrieval exists but decision logic is not visible

### 2. True Memory System

**Question**: Can the agent remember user preferences from last week?

**Diagnostic Questions**:
- Is there persistent memory across sessions?
- Does the system store user preferences, patterns, and context?
- Can the agent recall information from previous conversations?
- Is memory organized (short-term, long-term, working)?

**Code Checkpoints**:
- Check for memory service implementation
- Look for vector databases or persistent storage
- Verify memory retrieval and injection mechanisms
- Check memory expiry and capacity management

**Scoring**:
- **PASS**: Multi-tier memory with persistence, recall, and organized storage
- **FAIL**: No memory system or only in-session context
- **UNCLEAR**: Memory exists but persistence/recall not verified

### 3. Evaluation System

**Question**: Can you quantify how much better this project is than baseline?

**Diagnostic Questions**:
- Are there automated tests or evaluation frameworks?
- Does the system track metrics (success rate, accuracy, latency)?
- Can you show improvement over time with data?
- Is there A/B testing or benchmark comparison?

**Code Checkpoints**:
- Search for test files and evaluation scripts
- Check for metrics collection and logging
- Look for benchmark datasets or comparison tools
- Verify dashboard or reporting mechanisms

**Scoring**:
- **PASS**: Comprehensive evaluation with quantified metrics and benchmarks
- **FAIL**: No evaluation system or metrics
- **UNCLEAR**: Basic tests exist but no systematic evaluation

### 4. Single Agent Architecture

**Question**: If you fold the system prompt, how many agents remain?

**Diagnostic Questions**:
- Is there only one monolithic agent doing everything?
- Are responsibilities separated (planning, execution, critique)?
- Can agents specialize in different domains?
- Is there multi-agent coordination?

**Code Checkpoints**:
- Check agent definitions and workflow
- Look for specialized agents or workers
- Verify task delegation and coordination logic
- Examine state management for multi-agent support

**Scoring**:
- **PASS**: Multi-agent architecture with clear role separation
- **FAIL**: Single agent handling all tasks
- **UNCLEAR**: Multiple agents but roles not clearly defined

### 5. Multimodal Input Support

**Question**: If user sends a screenshot, does the flow break?

**Diagnostic Questions**:
- Can the system process images, audio, or video?
- Is there VLM (Vision Language Model) integration?
- Can users upload files beyond text?
- Does the agent understand visual context?

**Code Checkpoints**:
- Check for image/audio processing capabilities
- Look for multimodal model integration
- Verify file upload handlers
- Examine content type validation

**Scoring**:
- **PASS**: Full multimodal support (image, audio, video) with proper processing
- **FAIL**: Text-only system, breaks on non-text input
- **UNCLEAR**: Some multimodal support but not fully integrated

### 6. Dynamic Flow Adaptation

**Question**: When did the agent last change its plan due to intermediate results?

**Diagnostic Questions**:
- Can the agent modify its approach based on feedback?
- Is there conditional logic in workflows?
- Does the agent self-correct when errors occur?
- Can workflows branch based on intermediate outputs?

**Code Checkpoints**:
- Check workflow definitions for conditional transitions
- Look for error handling and recovery logic
- Verify feedback loops and self-correction mechanisms
- Examine state-based decision points

**Scoring**:
- **PASS**: Dynamic workflows with conditional logic and self-correction
- **FAIL**: Rigid, linear pipeline with no adaptation
- **UNCLEAR**: Some conditional logic but limited adaptation

### 7. Tool Call Recovery (Harness)

**Question**: Have tool calls failed, and did the agent recover itself?

**Diagnostic Questions**:
- Does the agent handle tool call failures gracefully?
- Is there retry logic or alternative approaches?
- Can the agent diagnose tool failures and adapt?
- Are there fallback mechanisms?

**Code Checkpoints**:
- Check tool execution wrappers
- Look for error handling in tool service
- Verify retry mechanisms and fallback strategies
- Examine agent behavior on tool failure

**Scoring**:
- **PASS**: Robust error handling with self-recovery and fallbacks
- **FAIL**: Tool failures break the flow, no recovery
- **UNCLEAR**: Basic error handling but no self-recovery

### 8. Self-Healing Capability

**Question**: Can the system automatically adapt to failures?

**Diagnostic Questions**:
- Does the agent learn from failures?
- Are there automatic fixes for common errors?
- Can the system update its own rules or constraints?
- Is there continuous improvement mechanism?

**Code Checkpoints**:
- Check for learning mechanisms
- Look for rule/constraint updates
- Verify automatic error correction
- Examine feedback integration

**Scoring**:
- **PASS**: Self-healing with automatic adaptation and learning
- **FAIL**: No self-healing, manual intervention required
- **UNCLEAR**: Some error correction but not systematic

---

## Must-Have Requirements

**All 3 must PASS before project is submission-ready.**

### 1. Autonomous Retrieval Decisions

**Verification Criteria**:
- [ ] Retrieval is conditional, not hardcoded
- [ ] LLM evaluates need for retrieval before acting
- [ ] Agent can select appropriate knowledge sources
- [ ] Retrieval sufficiency is validated

**Implementation Patterns**:
- Decision node before retrieval in workflow
- "need_retrieval" classification step
- Confidence scoring for retrieval necessity
- Multi-source selection logic

**Evidence Required**:
- Code showing conditional retrieval logic
- Decision criteria documentation
- Examples of retrieval refusal cases

### 2. Clear Retrieval Strategy

**Verification Criteria**:
- [ ] Strategy choice is documented with reasoning
- [ ] Trade-offs are articulated
- [ ] Alternative approaches were considered
- [ ] Strategy matches use case requirements

**Strategy Documentation Should Include**:
- Why GraphRAG vs vector search vs hybrid
- Why specific embedding model chosen
- Why particular chunking strategy used
- Performance vs accuracy trade-offs

**Evidence Required**:
- Design document or architecture decision records
- Code comments explaining strategy choices
- Benchmark results supporting decisions

### 3. MCP Tool Security Governance

**Verification Criteria**:
- [ ] Least privilege principle applied
- [ ] High-risk operations blocked or restricted
- [ ] Call auditing and logging implemented
- [ ] Permission controls in place

**Security Measures**:
- Tool permission classification (read/write/execute/admin)
- High-risk operation approval workflow
- Call frequency limits and quotas
- Audit trail for all tool invocations
- Sandbox isolation for dangerous operations

**Evidence Required**:
- Permission configuration files
- Audit log implementation
- Security policy documentation
- Risk classification matrix

---

## Advanced Features

**Target: At least 2 fully implemented.**

### 1. Multimodal Input

**Implementation Levels**:
- **Full**: Voice (Whisper) + Image (VLM) + Multimodal RAG integrated
- **Partial**: One modality supported (e.g., only images)
- **None**: Text-only

**Key Components**:
- Audio processing pipeline
- Image understanding integration
- Multimodal embedding and retrieval
- Unified context management

### 2. Tiered Memory

**Implementation Levels**:
- **Full**: Long-term (preferences) + Short-term (context) + Working (task) + Summary compression
- **Partial**: 2 tiers implemented
- **None**: No persistent memory

**Key Components**:
- Memory tier definitions and boundaries
- Storage mechanisms per tier
- Retrieval and injection logic
- Expiry and capacity management
- Importance scoring and decay

### 3. Planner-Executor Separation

**Implementation Levels**:
- **Full**: Planner (goal decomposition) + Executor (action) + Critic (validation) with feedback loops
- **Partial**: Planner + Executor without critic
- **None**: Single agent does everything

**Key Components**:
- Planner agent with task decomposition
- Executor agent(s) with specialized skills
- Critic agent with validation logic
- Inter-agent communication protocol
- Result aggregation and feedback

### 4. Skill Modularization

**Implementation Levels**:
- **Full**: Dynamic loading, pluggable architecture, progressive disclosure
- **Partial**: Skills exist but static loading
- **None**: All features hardcoded in system prompt

**Key Components**:
- Skill discovery and loading mechanism
- Progressive disclosure pattern (metadata → body → resources)
- Skill isolation and sandboxing
- Version management and updates

### 5. Human-in-the-Loop (HITL)

**Implementation Levels**:
- **Full**: Risk-graded strategy with approval workflows for high-risk operations
- **Partial**: Some operations require approval
- **None**: Fully autonomous, no human oversight

**Key Components**:
- Risk classification system (low/medium/high/critical)
- Approval workflow for medium+ risk operations
- Audit trail for human decisions
- Escalation procedures

### 6. Context Security

**Implementation Levels**:
- **Full**: Prompt injection defense + Policy gate + Schema validation + Data desensitization
- **Partial**: 2-3 security measures implemented
- **None**: No security measures

**Key Components**:
- Prompt injection detection and filtering
- Policy enforcement layer
- Input/output schema validation
- Sensitive data detection and masking
- Attack path documentation

---

## Expert Features

**Target: At least 1 deeply implemented with concrete examples.**

### 1. Evaluation System

**Implementation Depth**:
- **Deep**: Automated metrics collection, dashboard, benchmark comparison, continuous monitoring
- **Medium**: Basic metrics tracking and reporting
- **Shallow**: Manual testing only

**Key Metrics**:
- Tool call success rate
- Retrieval hit rate (relevant results / total queries)
- Task completion rate
- Average latency per operation
- User satisfaction scores
- Error recovery rate

### 2. Harness Engineering

**Implementation Depth**:
- **Deep**: Systematic constraint updates, automatic rule generation, sandbox hardening, failure learning
- **Medium**: Manual rule updates after failures
- **Shallow**: Ad-hoc fixes without systematic approach

**Key Practices**:
- Convert failures to test cases
- Update rule files automatically
- Add tool validation layers
- Tighten sandbox permissions
- Document failure patterns and fixes

### 3. Model Routing

**Implementation Depth**:
- **Deep**: Intent classification → Small model (simple) / Large model (complex) / Rules (validation) with cost tracking
- **Medium**: Manual model selection based on task type
- **Shallow**: Single model for all tasks

**Key Components**:
- Intent classification system
- Model capability matrix
- Cost-performance optimization
- Routing decision logic
- Fallback mechanisms

### 4. Vibe Coding Boundaries

**Implementation Depth**:
- **Deep**: Clear documentation of AI-assisted vs manual control points, quality gates, review processes
- **Medium**: Some AI usage documented
- **Shallow**: No clear boundaries

**Key Documentation**:
- Which tasks are AI-assisted
- Which tasks require manual review
- Quality assurance processes
- Human oversight points
- Tool usage boundaries

---

## Scoring Guidelines

### Overall Rating Calculation

**Toy Project**: 3+ FAIL in Tier 1
- Action: Must fix critical issues before proceeding

**Demo Project**: 1-2 FAIL in Tier 1
- Action: Address remaining toy indicators

**Engineering Project**: 0 FAIL in Tier 1, all Tier 2 PASS, 2+ Tier 3 implemented
- Action: Optimize and add Tier 4 features

**Production Project**: Engineering + 1+ Tier 4 deeply implemented
- Action: Ready for deployment and scaling

### Readiness Score Formula

```
Readiness = (Tier1_PASS / 8 * 30%) + 
            (Tier2_PASS / 3 * 30%) + 
            (Tier3_implemented / 6 * 25%) + 
            (Tier4_implemented / 4 * 15%)
```

### Report Template

```markdown
## Project Assessment Report

**Overall Rating**: [Toy/Demo/Engineering/Production]
**Readiness Score**: [XX%]

### Critical Issues (Tier 1 FAILs)
1. [Issue description] - [Impact] - [Fix priority]

### Blockers (Tier 2 not met)
1. [Requirement] - [Current status] - [Action needed]

### Strengths
1. [Implemented feature] - [Impact]

### Improvement Roadmap
**Phase 1** (Critical - Week 1-2):
- [Priority 1 fix]
- [Priority 2 fix]

**Phase 2** (Must-Have - Week 3-4):
- [Tier 2 implementation]

**Phase 3** (Advanced - Month 2):
- [Tier 3 feature selection and implementation]

**Phase 4** (Expert - Month 3):
- [Tier 4 differentiation]

### Interview Talking Points
- Problem encountered: [X]
- Design decision: [Y]
- Trade-offs considered: [Z]
- Results achieved: [Metrics]
```
