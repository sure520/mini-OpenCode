# Project Improvement Guide

Implementation patterns, code examples, and best practices for transforming toy/demo projects into engineering-grade systems.

## Table of Contents

1. [Implementing Autonomous Retrieval](#implementing-autonomous-retrieval)
2. [Designing Retrieval Strategy](#designing-retrieval-strategy)
3. [MCP Security Governance](#mcp-security-governance)
4. [Building Tiered Memory](#building-tiered-memory)
5. [Planner-Executor Architecture](#planner-executor-architecture)
6. [Evaluation System Setup](#evaluation-system-setup)
7. [Harness Engineering](#harness-engineering)
8. [Model Routing Implementation](#model-routing-implementation)

---

## Implementing Autonomous Retrieval

### Problem
Agent retrieves on every query, wasting tokens and latency, even when not needed.

### Solution Pattern: Conditional Retrieval Decision Node

```python
# Add decision step before retrieval in workflow
def should_retrieve(state: AgentState) -> str:
    """LLM evaluates if retrieval is needed."""
    
    # Use lightweight model for classification
    decision_prompt = f"""
    User query: {state.user_query}
    
    Determine if external knowledge retrieval is needed:
    - YES: Query requires facts, documentation, or external context
    - NO: Query is conversational, creative, or based on existing context
    
    Consider:
    1. Can this be answered from conversation history?
    2. Does this require up-to-date information?
    3. Is this asking for specific technical details?
    
    Response format: YES/NO with brief reason
    """
    
    response = llm.invoke(decision_prompt)
    decision = parse_decision(response)
    
    if decision == "YES":
        # Also decide which source to query
        sources = select_knowledge_sources(state.user_query)
        state.retrieval_sources = sources
        return "retrieve"
    else:
        state.retrieval_needed = False
        return "skip_retrieval"

# Workflow integration
workflow.add_conditional_edges(
    "decision_node",
    should_retrieve,
    {
        "retrieve": "retrieval_step",
        "skip_retrieval": "response_generation"
    }
)
```

### Validation Sufficiency

```python
def validate_retrieval_sufficiency(retrieved_docs, query) -> bool:
    """Check if retrieved information is sufficient."""
    
    validation_prompt = f"""
    Query: {query}
    
    Retrieved information:
    {format_docs(retrieved_docs)}
    
    Questions:
    1. Does this information directly answer the query?
    2. Are there critical gaps?
    3. Should we retrieve from additional sources?
    
    Response: SUFFICIENT/INSUFFICIENT with reason
    """
    
    response = llm.invoke(validation_prompt)
    return "SUFFICIENT" in response
```

### Implementation Checklist
- [ ] Add decision node before retrieval
- [ ] Implement source selection logic
- [ ] Add sufficiency validation
- [ ] Track retrieval refusal cases
- [ ] Log decision confidence scores

---

## Designing Retrieval Strategy

### Strategy Selection Framework

| Use Case | Recommended Strategy | Why |
|----------|---------------------|-----|
| Technical documentation | GraphRAG | Preserves relationships between concepts |
| FAQ/QA | Dense vector search | Fast, accurate for direct questions |
| Multi-source research | Hybrid (dense + sparse) | Balances recall and precision |
| Real-time data | API + caching | Freshness over completeness |
| Code examples | Semantic + exact match | Need both concept and syntax |

### GraphRAG vs Vector Search Decision

```markdown
# Architecture Decision Record: Retrieval Strategy

## Decision
Use [GraphRAG / Vector Search / Hybrid] for knowledge retrieval.

## Context
- Project type: [AI coding agent / QA bot / Research assistant]
- Data characteristics: [Structured docs / Unstructured text / Mixed]
- Query patterns: [Fact-finding / Exploratory / Multi-hop]
- Performance requirements: [Latency < 500ms / Accuracy > 90%]

## Alternatives Considered

### Option 1: Pure Vector Search
- Pros: Fast, simple, well-supported
- Cons: Loses document structure, poor multi-hop reasoning
- Score: 7/10 for our use case

### Option 2: GraphRAG
- Pros: Preserves relationships, enables multi-hop queries
- Cons: Complex setup, slower, requires graph construction
- Score: 9/10 for our use case

### Option 3: Hybrid Approach
- Pros: Best of both worlds, flexible
- Cons: Complex ranking logic, maintenance overhead
- Score: 8/10 for our use case

## Decision Rationale
We chose GraphRAG because:
1. Our queries often require understanding relationships (e.g., "how does X affect Y?")
2. Documentation has clear hierarchical structure
3. Multi-hop reasoning is critical for coding tasks
4. Performance overhead acceptable given batch processing

## Trade-offs Accepted
- 30% higher latency for 40% better accuracy on complex queries
- Additional complexity in graph maintenance
- Higher storage requirements (2x vs pure vector)

## Validation Metrics
- Retrieval hit rate: Target > 85%
- Multi-hop query accuracy: Target > 75%
- Average latency: < 1000ms
```

### Implementation Checklist
- [ ] Document strategy choice with ADR (Architecture Decision Record)
- [ ] Benchmark against alternatives
- [ ] Define success metrics
- [ ] Implement fallback strategy
- [ ] Create monitoring dashboard

---

## MCP Security Governance

### Permission Classification System

```python
from enum import Enum
from typing import Set

class ToolRiskLevel(Enum):
    LOW = "low"           # Read-only operations
    MEDIUM = "medium"     # Local state changes
    HIGH = "high"         # External API calls, file writes
    CRITICAL = "critical" # Destructive operations

class ToolPermission:
    def __init__(self, name: str, risk: ToolRiskLevel, requires_approval: bool = False):
        self.name = name
        self.risk = risk
        self.requires_approval = requires_approval
        self.max_calls_per_hour = self._set_limits()
    
    def _set_limits(self) -> int:
        limits = {
            ToolRiskLevel.LOW: 1000,
            ToolRiskLevel.MEDIUM: 100,
            ToolRiskLevel.HIGH: 20,
            ToolRiskLevel.CRITICAL: 0  # Must be approved
        }
        return limits[self.risk]

# Tool registry with permissions
TOOL_REGISTRY = {
    "read_file": ToolPermission("read_file", ToolRiskLevel.LOW),
    "write_file": ToolPermission("write_file", ToolRiskLevel.HIGH, requires_approval=True),
    "delete_file": ToolPermission("delete_file", ToolRiskLevel.CRITICAL, requires_approval=True),
    "bash": ToolPermission("bash", ToolRiskLevel.HIGH, requires_approval=True),
    "web_search": ToolPermission("web_search", ToolRiskLevel.MEDIUM),
    "send_email": ToolPermission("send_email", ToolRiskLevel.CRITICAL, requires_approval=True),
}
```

### Audit Logging

```python
import logging
from datetime import datetime

class ToolCallAudit:
    def __init__(self):
        self.logger = logging.getLogger("tool_audit")
        self.logger.setLevel(logging.INFO)
        
        # Separate audit log file
        handler = logging.FileHandler("audit/tool_calls.log")
        handler.setFormatter(logging.Formatter(
            '%(asctime)s | %(levelname)s | %(message)s'
        ))
        self.logger.addHandler(handler)
    
    def log_call(self, tool_name: str, params: dict, result: str, 
                 agent_id: str, risk_level: str, approved: bool = False):
        audit_entry = {
            "timestamp": datetime.now().isoformat(),
            "agent_id": agent_id,
            "tool": tool_name,
            "risk_level": risk_level,
            "params_summary": self._sanitize_params(params),
            "result_truncated": result[:200],
            "approved": approved,
        }
        
        self.logger.info(f"TOOL_CALL | {audit_entry}")
    
    def _sanitize_params(self, params: dict) -> str:
        """Remove sensitive information from params."""
        sensitive_keys = {"api_key", "password", "token", "secret"}
        sanitized = {k: "***REDACTED***" if k in sensitive_keys else v 
                    for k, v in params.items()}
        return str(sanitized)

# Usage in tool execution
audit = ToolCallAudit()

def execute_tool(tool_name: str, params: dict, agent_id: str):
    permission = TOOL_REGISTRY[tool_name]
    
    # Check if approval needed
    if permission.requires_approval:
        if not request_human_approval(tool_name, params):
            raise PermissionError(f"Tool {tool_name} requires human approval")
    
    # Execute tool
    result = call_tool(tool_name, params)
    
    # Audit log
    audit.log_call(
        tool_name=tool_name,
        params=params,
        result=result,
        agent_id=agent_id,
        risk_level=permission.risk.value,
        approved=permission.requires_approval
    )
    
    return result
```

### High-Risk Operation Blocking

```python
def validate_tool_call(tool_name: str, params: dict) -> ValidationResult:
    """Block dangerous operations before execution."""
    
    # Critical operation blacklist
    BLACKLISTED_COMMANDS = [
        "rm -rf /",
        "DROP DATABASE",
        "DELETE FROM users",
        "format C:",
        "sudo rm -rf",
    ]
    
    # Check for dangerous patterns
    if tool_name == "bash":
        command = params.get("command", "")
        for blocked in BLACKLISTED_COMMANDS:
            if blocked.lower() in command.lower():
                return ValidationResult(
                    allowed=False,
                    reason=f"Command contains blacklisted operation: {blocked}"
                )
    
    # File operation validation
    if tool_name in ["write_file", "delete_file"]:
        path = params.get("path", "")
        if not is_within_project_root(path):
            return ValidationResult(
                allowed=False,
                reason=f"Path {path} is outside project directory"
            )
    
    return ValidationResult(allowed=True)
```

### Implementation Checklist
- [ ] Classify all tools by risk level
- [ ] Implement permission checking
- [ ] Add audit logging
- [ ] Create approval workflow for HIGH/CRITICAL
- [ ] Block blacklisted operations
- [ ] Validate paths and parameters
- [ ] Set rate limits per tool
- [ ] Regular security review

---

## Building Tiered Memory

### Three-Tier Architecture

```python
from datetime import datetime, timedelta
from typing import List, Optional

class MemoryTier:
    """Base class for memory tiers."""
    def __init__(self, capacity: int, ttl_hours: Optional[int] = None):
        self.capacity = capacity
        self.ttl = timedelta(hours=ttl_hours) if ttl_hours else None
        self.items = []
    
    def add(self, item: dict):
        item["timestamp"] = datetime.now()
        self.items.append(item)
        self._enforce_capacity()
    
    def retrieve(self, query: str) -> List[dict]:
        raise NotImplementedError
    
    def _enforce_capacity(self):
        if len(self.items) > self.capacity:
            self.items = self.items[-self.capacity:]
    
    def _filter_expired(self):
        if self.ttl:
            cutoff = datetime.now() - self.ttl
            self.items = [item for item in self.items 
                         if item["timestamp"] > cutoff]


class ShortTermMemory(MemoryTier):
    """Current session context (last 100 messages)."""
    def __init__(self):
        super().__init__(capacity=100, ttl_hours=24)
    
    def retrieve(self, query: str) -> List[dict]:
        """Simple recency-based retrieval."""
        self._filter_expired()
        return self.items[-20:]  # Last 20 messages


class WorkingMemory(MemoryTier):
    """Task-specific context (24h expiry, importance-scored)."""
    def __init__(self):
        super().__init__(capacity=10, ttl_hours=24)
    
    def add(self, item: dict):
        item["importance"] = self._calculate_importance(item)
        super().add(item)
    
    def retrieve(self, query: str) -> List[dict]:
        """Retrieve by relevance and importance."""
        self._filter_expired()
        # Score by importance + recency
        scored = []
        for item in self.items:
            recency_score = (datetime.now() - item["timestamp"]).total_seconds()
            relevance = item.get("importance", 0.5)
            score = relevance / (recency_score + 1)
            scored.append((score, item))
        
        scored.sort(reverse=True)
        return [item for score, item in scored[:5]]
    
    def _calculate_importance(self, item: dict) -> float:
        """Heuristic importance scoring."""
        importance = 0.5
        if item.get("type") == "user_preference":
            importance += 0.3
        if item.get("type") == "task_context":
            importance += 0.2
        return min(importance, 1.0)


class LongTermMemory:
    """Persistent memory with vector storage and time decay."""
    def __init__(self, vector_store, half_life_days: int = 30):
        self.vector_store = vector_store
        self.half_life = timedelta(days=half_life_days)
    
    def store(self, text: str, metadata: dict):
        """Store with timestamp for decay calculation."""
        metadata["stored_at"] = datetime.now().isoformat()
        metadata["importance"] = metadata.get("importance", 0.7)
        self.vector_store.add(text, metadata)
    
    def retrieve(self, query: str, top_k: int = 5) -> List[dict]:
        """Retrieve with time decay applied."""
        results = self.vector_store.search(query, top_k=top_k * 2)
        
        # Apply time decay
        decayed_results = []
        for result in results:
            stored_at = datetime.fromisoformat(result["metadata"]["stored_at"])
            age = datetime.now() - stored_at
            
            # Exponential decay: importance * (0.5 ^ (age / half_life))
            decay_factor = 0.5 ** (age.total_seconds() / self.half_life.total_seconds())
            original_importance = result["metadata"]["importance"]
            decayed_importance = original_importance * decay_factor
            
            result["metadata"]["decayed_importance"] = decayed_importance
            decayed_results.append(result)
        
        # Re-sort by decayed importance
        decayed_results.sort(
            key=lambda x: x["metadata"]["decayed_importance"], 
            reverse=True
        )
        
        return decayed_results[:top_k]


class TieredMemorySystem:
    """Unified interface for all memory tiers."""
    def __init__(self, config: dict):
        self.short_term = ShortTermMemory()
        self.working = WorkingMemory()
        self.long_term = LongTermMemory(
            vector_store=config["vector_store"],
            half_life_days=config.get("half_life_days", 30)
        )
    
    def add_message(self, message: dict, tier: str = "short_term"):
        """Add message to appropriate tier."""
        if tier == "short_term":
            self.short_term.add(message)
        elif tier == "working":
            self.working.add(message)
        elif tier == "long_term":
            self.long_term.store(message["content"], message.get("metadata", {}))
    
    def retrieve_context(self, query: str) -> str:
        """Retrieve from all tiers and format for LLM."""
        context_parts = []
        
        # Short-term: recent conversation
        short_term = self.short_term.retrieve(query)
        if short_term:
            context_parts.append("## Recent Conversation")
            context_parts.extend([msg["content"] for msg in short_term])
        
        # Working: active task context
        working = self.working.retrieve(query)
        if working:
            context_parts.append("## Active Task Context")
            context_parts.extend([item["content"] for item in working])
        
        # Long-term: persistent memories
        long_term = self.long_term.retrieve(query, top_k=3)
        if long_term:
            context_parts.append("## Relevant Past Memories")
            for mem in long_term:
                context_parts.append(f"[importance: {mem['metadata']['decayed_importance']:.2f}] {mem['content']}")
        
        return "\n\n".join(context_parts)
```

### Implementation Checklist
- [ ] Implement short-term memory (session context)
- [ ] Implement working memory (task context with importance)
- [ ] Implement long-term memory (vector store with decay)
- [ ] Add memory retrieval and injection to prompt
- [ ] Configure capacity and TTL per tier
- [ ] Add importance scoring logic
- [ ] Implement time decay function
- [ ] Test cross-session recall

---

## Planner-Executor Architecture

### Multi-Agent Workflow

```python
from langgraph.graph import StateGraph, END
from typing import List, Literal

class MultiAgentState(Total):
    goal: str
    subtasks: List[dict]
    current_task: Optional[dict]
    results: List[dict]
    critique: Optional[str]
    iteration: int

# Planner Agent
def planner_agent(state: MultiAgentState) -> dict:
    """Decompose goal into subtasks with topological ordering."""
    prompt = f"""
    Goal: {state.goal}
    
    Decompose this goal into executable subtasks.
    For each subtask, specify:
    1. task_id: unique identifier
    2. description: what to do
    3. dependencies: list of task_ids that must complete first
    4. assigned_agent: 'coder', 'debugger', or 'tester'
    5. expected_output: what success looks like
    
    Return as JSON array.
    """
    
    response = llm.invoke(prompt)
    subtasks = parse_json(response)
    
    # Topological sort
    sorted_tasks = topological_sort(subtasks)
    
    return {"subtasks": sorted_tasks, "iteration": state.iteration + 1}

# Executor Agent (specialized workers)
def executor_agent(state: MultiAgentState, agent_type: str) -> dict:
    """Execute assigned subtask."""
    current_task = state.current_task
    
    if agent_type == "coder":
        result = execute_coding_task(current_task)
    elif agent_type == "debugger":
        result = execute_debugging_task(current_task)
    elif agent_type == "tester":
        result = execute_testing_task(current_task)
    
    return {"results": state.results + [result]}

# Critic Agent
def critic_agent(state: MultiAgentState) -> dict:
    """Validate executor results against expected output."""
    current_task = state.current_task
    result = state.results[-1]
    
    prompt = f"""
    Task: {current_task['description']}
    Expected output: {current_task['expected_output']}
    Actual result: {result}
    
    Evaluate:
    1. Does result meet requirements? (YES/NO)
    2. What's missing or incorrect?
    3. Should we retry or proceed?
    
    Response: PASS/FAIL with critique
    """
    
    response = llm.invoke(prompt)
    evaluation = parse_evaluation(response)
    
    if evaluation == "FAIL":
        # Loop back to executor with feedback
        return {"critique": critique, "iteration": state.iteration}
    else:
        return {"critique": None}

# Workflow definition
workflow = StateGraph(MultiAgentState)

workflow.add_node("planner", planner_agent)
workflow.add_node("coder", lambda s: executor_agent(s, "coder"))
workflow.add_node("debugger", lambda s: executor_agent(s, "debugger"))
workflow.add_node("tester", lambda s: executor_agent(s, "tester"))
workflow.add_node("critic", critic_agent)

# Conditional routing based on task assignment
def route_task(state: MultiAgentState) -> str:
    return state.current_task["assigned_agent"]

workflow.add_conditional_edges(
    "select_task",
    route_task,
    {"coder": "coder", "debugger": "debugger", "tester": "tester"}
)

# Critic decides: retry or next task
def critic_decision(state: MultiAgentState) -> str:
    if state.critique and state.iteration < 3:
        return "retry"  # Loop back with feedback
    else:
        return "next_task"

workflow.add_conditional_edges(
    "critic",
    critic_decision,
    {"retry": "select_task", "next_task": "check_completion"}
)

workflow.set_entry_point("planner")
workflow.set_finish_point("check_completion")
```

### Implementation Checklist
- [ ] Define planner agent with task decomposition
- [ ] Create specialized executor agents
- [ ] Implement critic agent with validation
- [ ] Add inter-agent communication protocol
- [ ] Build result aggregation logic
- [ ] Implement feedback loops
- [ ] Set iteration limits (max 3 retries)
- [ ] Add progress tracking

---

## Evaluation System Setup

### Metrics Collection

```python
import time
from dataclasses import dataclass, field
from typing import Dict, List

@dataclass
class ToolCallMetrics:
    total_calls: int = 0
    successful_calls: int = 0
    failed_calls: int = 0
    recovery_attempts: int = 0
    successful_recoveries: int = 0
    latencies: List[float] = field(default_factory=list)
    
    @property
    def success_rate(self) -> float:
        return self.successful_calls / max(self.total_calls, 1)
    
    @property
    def avg_latency(self) -> float:
        return sum(self.latencies) / max(len(self.latencies), 1)
    
    @property
    def recovery_rate(self) -> float:
        return self.successful_recoveries / max(self.recovery_attempts, 1)

@dataclass
class RetrievalMetrics:
    total_queries: int = 0
    relevant_results: int = 0
    retrieval_refusals: int = 0
    sufficiency_checks: int = 0
    sufficient_retrievals: int = 0
    
    @property
    def hit_rate(self) -> float:
        return self.relevant_results / max(self.total_queries, 1)
    
    @property
    def sufficiency_rate(self) -> float:
        return self.sufficient_retrievals / max(self.sufficiency_checks, 1)

@dataclass
class TaskMetrics:
    total_tasks: int = 0
    completed_tasks: int = 0
    failed_tasks: int = 0
    avg_iterations: float = 0.0
    user_satisfaction_scores: List[int] = field(default_factory=list)
    
    @property
    def completion_rate(self) -> float:
        return self.completed_tasks / max(self.total_tasks, 1)
    
    @property
    def avg_satisfaction(self) -> float:
        return sum(self.user_satisfaction_scores) / max(len(self.user_satisfaction_scores), 1)

class EvaluationDashboard:
    def __init__(self):
        self.tool_metrics = ToolCallMetrics()
        self.retrieval_metrics = RetrievalMetrics()
        self.task_metrics = TaskMetrics()
    
    def record_tool_call(self, success: bool, latency: float, recovered: bool = False):
        self.tool_metrics.total_calls += 1
        if success:
            self.tool_metrics.successful_calls += 1
        else:
            self.tool_metrics.failed_calls += 1
        
        self.tool_metrics.latencies.append(latency)
        
        if recovered:
            self.tool_metrics.recovery_attempts += 1
            if success:
                self.tool_metrics.successful_recoveries += 1
    
    def record_retrieval(self, relevant: bool, refused: bool = False, sufficient: bool = False):
        self.retrieval_metrics.total_queries += 1
        if relevant:
            self.retrieval_metrics.relevant_results += 1
        if refused:
            self.retrieval_metrics.retrieval_refusals += 1
        if sufficient:
            self.retrieval_metrics.sufficiency_checks += 1
            self.retrieval_metrics.sufficient_retrievals += 1
    
    def record_task(self, completed: bool, iterations: int, satisfaction: int = None):
        self.task_metrics.total_tasks += 1
        if completed:
            self.task_metrics.completed_tasks += 1
        else:
            self.task_metrics.failed_tasks += 1
        
        # Running average for iterations
        n = self.task_metrics.total_tasks
        current_avg = self.task_metrics.avg_iterations
        self.task_metrics.avg_iterations = current_avg + (iterations - current_avg) / n
        
        if satisfaction:
            self.task_metrics.user_satisfaction_scores.append(satisfaction)
    
    def generate_report(self) -> dict:
        return {
            "tool_call_success_rate": f"{self.tool_metrics.success_rate:.2%}",
            "tool_call_avg_latency": f"{self.tool_metrics.avg_latency:.2f}s",
            "tool_recovery_rate": f"{self.tool_metrics.recovery_rate:.2%}",
            "retrieval_hit_rate": f"{self.retrieval_metrics.hit_rate:.2%}",
            "retrieval_sufficiency_rate": f"{self.retrieval_metrics.sufficiency_rate:.2%}",
            "retrieval_refusal_rate": f"{self.retrieval_metrics.retrieval_refusals / max(self.retrieval_metrics.total_queries, 1):.2%}",
            "task_completion_rate": f"{self.task_metrics.completion_rate:.2%}",
            "avg_task_iterations": f"{self.task_metrics.avg_iterations:.1f}",
            "avg_user_satisfaction": f"{self.task_metrics.avg_satisfaction:.1f}/5",
        }
```

### Benchmark Comparison

```python
def run_benchmark(test_cases: List[dict], baseline_metrics: dict) -> dict:
    """Run benchmark and compare against baseline."""
    
    dashboard = EvaluationDashboard()
    
    for test in test_cases:
        start_time = time.time()
        result = run_test_case(test)
        latency = time.time() - start_time
        
        dashboard.record_tool_call(
            success=result["tool_success"],
            latency=latency
        )
        dashboard.record_retrieval(
            relevant=result["retrieval_relevant"],
            sufficient=result["retrieval_sufficient"]
        )
        dashboard.record_task(
            completed=result["task_completed"],
            iterations=result["iterations"]
        )
    
    current_metrics = dashboard.generate_report()
    
    # Calculate improvement
    improvements = {}
    for key in current_metrics:
        if key in baseline_metrics:
            current_val = parse_metric(current_metrics[key])
            baseline_val = parse_metric(baseline_metrics[key])
            improvement = (current_val - baseline_val) / baseline_val * 100
            improvements[key] = f"{improvement:+.1f}%"
    
    return {
        "current": current_metrics,
        "baseline": baseline_metrics,
        "improvements": improvements
    }
```

### Implementation Checklist
- [ ] Set up metrics collection for tool calls
- [ ] Track retrieval hit rate and sufficiency
- [ ] Monitor task completion rate
- [ ] Implement latency tracking
- [ ] Add user satisfaction collection
- [ ] Create benchmark test suite
- [ ] Build dashboard/reporting
- [ ] Set up continuous monitoring

---

## Harness Engineering

### Systematic Constraint Updates

```python
import json
from pathlib import Path

class ConstraintManager:
    def __init__(self, rules_file: Path):
        self.rules_file = rules_file
        self.rules = self._load_rules()
    
    def _load_rules(self) -> dict:
        if self.rules_file.exists():
            return json.loads(self.rules_file.read_text())
        return {"constraints": [], "validations": []}
    
    def add_constraint_from_failure(self, failure: dict):
        """Convert failure into system constraint."""
        constraint = {
            "type": "tool_validation",
            "tool": failure["tool_name"],
            "pattern": failure["failure_pattern"],
            "validation_rule": failure["suggested_fix"],
            "added_at": datetime.now().isoformat(),
            "trigger_count": 1
        }
        
        # Check if similar constraint exists
        existing = self._find_similar_constraint(constraint)
        if existing:
            existing["trigger_count"] += 1
        else:
            self.rules["constraints"].append(constraint)
        
        self._save_rules()
    
    def _find_similar_constraint(self, new_constraint: dict) -> Optional[dict]:
        for constraint in self.rules["constraints"]:
            if (constraint["tool"] == new_constraint["tool"] and
                constraint["pattern"] == new_constraint["pattern"]):
                return constraint
        return None
    
    def _save_rules(self):
        self.rules_file.write_text(json.dumps(self.rules, indent=2))
    
    def validate_tool_call(self, tool_name: str, params: dict) -> ValidationResult:
        """Apply constraints before tool execution."""
        for constraint in self.rules["constraints"]:
            if constraint["tool"] == tool_name:
                if self._matches_pattern(params, constraint["pattern"]):
                    if not self._apply_validation(params, constraint["validation_rule"]):
                        return ValidationResult(
                            allowed=False,
                            reason=f"Violates constraint: {constraint['pattern']}"
                        )
        
        return ValidationResult(allowed=True)

# Failure learning loop
def learn_from_failure(failure: dict, constraint_manager: ConstraintManager):
    """Analyze failure and update system constraints."""
    
    # Extract failure pattern
    pattern = extract_pattern(failure)
    
    # Generate validation rule
    validation_rule = generate_fix(failure)
    
    # Add to constraint manager
    constraint_manager.add_constraint_from_failure({
        "tool_name": failure["tool"],
        "failure_pattern": pattern,
        "suggested_fix": validation_rule
    })
    
    # Update test suite
    add_test_case(failure)
    
    # Log for review
    log_failure_analysis(failure, pattern, validation_rule)
```

### Sandbox Hardening

```python
class SandboxPolicy:
    def __init__(self):
        self.resource_limits = {
            "cpu_seconds": 60,
            "memory_mb": 512,
            "disk_mb": 100,
            "max_processes": 10,
            "network": False  # No network access by default
        }
        
        self.allowed_commands = {
            "read", "list", "grep", "cat", "python", "node"
        }
        
        self.blocked_commands = {
            "rm", "sudo", "chmod", "chown", "mkfs", "dd"
        }
    
    def tighten_after_failure(self, failure_type: str):
        """Progressively restrict sandbox after failures."""
        if failure_type == "resource_exhaustion":
            self.resource_limits["cpu_seconds"] *= 0.8
            self.resource_limits["memory_mb"] *= 0.8
        elif failure_type == "forbidden_command":
            # Add to blocked list
            self.blocked_commands.add(failure_type["command"])
        elif failure_type == "network_abuse":
            self.resource_limits["network"] = False
        
        self._update_docker_config()
    
    def _update_docker_config(self):
        """Generate Docker run parameters from policy."""
        config = {
            "cpus": str(self.resource_limits["cpu_seconds"] / 60),
            "memory": f"{self.resource_limits['memory_mb']}m",
            "storage_opt": f"size={self.resource_limits['disk_mb']}m",
            "pids-limit": str(self.resource_limits["max_processes"]),
            "network": "none" if not self.resource_limits["network"] else "bridge"
        }
        # Update docker-compose or run command
        save_docker_config(config)
```

### Implementation Checklist
- [ ] Implement constraint manager
- [ ] Add failure pattern extraction
- [ ] Create automatic rule generation
- [ ] Build test case generator from failures
- [ ] Implement sandbox policy manager
- [ ] Add progressive hardening
- [ ] Set up failure analysis logging
- [ ] Regular constraint review process

---

## Model Routing Implementation

### Intent Classification and Routing

```python
from enum import Enum

class IntentComplexity(Enum):
    SIMPLE = "simple"       # Factual queries, simple commands
    MODERATE = "moderate"   # Multi-step tasks, moderate reasoning
    COMPLEX = "complex"     # Deep reasoning, creative tasks, debugging

class ModelRouter:
    def __init__(self):
        self.models = {
            "simple": LLM(model="gpt-3.5-turbo", cost_per_token=0.000001),
            "moderate": LLM(model="gpt-4", cost_per_token=0.00003),
            "complex": LLM(model="gpt-4-turbo", cost_per_token=0.0001)
        }
        
        self.cost_tracker = {m: 0.0 for m in self.models}
    
    def classify_intent(self, query: str) -> IntentComplexity:
        """Use lightweight classifier to determine complexity."""
        prompt = f"""
        Classify this query's complexity:
        Query: {query}
        
        Criteria:
        - SIMPLE: Factual questions, single commands, basic information
        - MODERATE: Multi-step tasks, moderate analysis, standard coding
        - COMPLEX: Deep debugging, architecture design, creative solutions, multi-concept reasoning
        
        Response: SIMPLE/MODERATE/COMPLEX with brief reason
        """
        
        response = classifier_llm.invoke(prompt)
        return parse_complexity(response)
    
    def route_request(self, query: str) -> LLM:
        """Route to appropriate model based on intent."""
        complexity = self.classify_intent(query)
        
        # Route to model
        model = self.models[complexity.value]
        
        # Check if should use deterministic rules instead
        if self.should_use_rules(query):
            return self.execute_deterministic(query)
        
        return model
    
    def should_use_rules(self, query: str) -> bool:
        """Check if deterministic rules are more appropriate."""
        # Pattern matching for rule-based responses
        rule_patterns = [
            r"what.*time.*now",  # Time queries
            r"calculate.*\d+.*[\+\-\*/]",  # Math calculations
            r"convert.*\d+.*\w+.*to.*\w+",  # Unit conversions
        ]
        
        for pattern in rule_patterns:
            if re.match(pattern, query.lower()):
                return True
        
        return False
    
    def execute_deterministic(self, query: str) -> str:
        """Handle with deterministic rules."""
        if "what time" in query.lower():
            return datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        elif "calculate" in query.lower():
            return eval_math_expression(query)
        # Add more rules
        
        return None  # Fall back to LLM
    
    def track_cost(self, model_key: str, tokens_used: int):
        """Track cost per model."""
        cost = tokens_used * self.models[model_key].cost_per_token
        self.cost_tracker[model_key] += cost
    
    def get_cost_report(self) -> dict:
        return {
            "costs": self.cost_tracker,
            "total_cost": sum(self.cost_tracker.values()),
            "routing_distribution": self._calculate_distribution()
        }
    
    def _calculate_distribution(self) -> dict:
        # Calculate how many requests went to each model
        pass
```

### Implementation Checklist
- [ ] Implement intent classifier
- [ ] Define model capability matrix
- [ ] Set up routing logic
- [ ] Add deterministic rule engine
- [ ] Implement cost tracking
- [ ] Build routing analytics dashboard
- [ ] Add fallback mechanisms
- [ ] Optimize routing based on performance data

---

## Quick Reference: Priority Order

When improving from toy to engineering project, follow this order:

1. **Week 1-2**: Fix Tier 1 toy indicators (critical)
2. **Week 3-4**: Implement all Tier 2 must-haves
3. **Month 2**: Select and implement 2 Tier 3 advanced features
4. **Month 3**: Add 1 Tier 4 expert feature + evaluation system

**Remember**: Interviewers want to hear about problems encountered, design decisions, and trade-offs. Not "I used framework X".
