"""Memory system — engineered architecture with pluggable providers.

New architecture (hermes-agent aligned):
- MemoryProvider ABC: Pluggable provider lifecycle contract
- MemoryManager: Single orchestration point for all providers
- MemoryStore: Agent-driven file persistence (MEMORY.md / USER.md)
- ContextCompressor: Multi-stage intelligent compression
- Security: Injection/exfiltration scanning
- StreamingContextScrubber: Memory-context tag filtering in streams

Provider registration:
    from mini_opencode.services.memory import MemoryManager, MemoryStore, Mem0Provider

    manager = MemoryManager()
    manager.add_provider(MemoryStore(storage_dir=path))
    manager.add_provider(Mem0Provider(user_id="user123"))
    await manager.initialize_all(session_id="xxx")

Legacy (preserved for backward compat):
- TieredMemoryManager, ShortTermStore, WorkingStore
- DecayCalculator, ImportanceScorer
"""

# -- New architecture exports --
from .agents_md_provider import AgentsMdProvider, default_agents_md_paths
from .compressor import ContextCompressor
from .local_store import LocalMemoryProvider
from .manager import MemoryManager, build_memory_context_block, sanitize_context
from .mem0_provider import Mem0Provider
from .provider import MemoryProvider
from .scrubber import StreamingContextScrubber
from .security import scan_memory_content
from .store import MemoryStore

# -- Legacy exports (backward compat) --
from ._mem0_utils import init_mem0_client  # noqa: F401
from .decay import (
    DecayCalculator,
    calculate_access_boost,
    calculate_relevance_score,
    calculate_time_decay,
    get_decay_tier,
)
from .importance import (
    DEFAULT_FEEDBACK_WEIGHTS,
    ContentAnalyzer,
    FeedbackEvent,
    FeedbackSignal,
    ImportanceMetrics,
    ImportanceScorer,
)
from .tiered_memory import (
    ShortTermStore,
    TieredMemoryManager,
    WorkingStore,
)
from .types import (
    CATEGORY_IMPORTANCE_SCORES,
    LongTermMemory,
    Memory,
    MemoryCategory,
    MemorySearchResult,
    MemoryTier,
    ShortTermMemory,
    TieredMemoryConfig,
    WorkingMemory,
)

__all__ = [
    # New architecture
    "AgentsMdProvider",
    "default_agents_md_paths",
    "MemoryProvider",
    "MemoryManager",
    "MemoryStore",
    "ContextCompressor",
    "Mem0Provider",
    "LocalMemoryProvider",
    "StreamingContextScrubber",
    "build_memory_context_block",
    "sanitize_context",
    "scan_memory_content",
    # Types
    "Memory",
    "MemoryTier",
    "MemoryCategory",
    "ShortTermMemory",
    "WorkingMemory",
    "LongTermMemory",
    "MemorySearchResult",
    "TieredMemoryConfig",
    "CATEGORY_IMPORTANCE_SCORES",
    # Decay
    "calculate_time_decay",
    "calculate_access_boost",
    "calculate_relevance_score",
    "get_decay_tier",
    "DecayCalculator",
    # Importance
    "FeedbackSignal",
    "FeedbackEvent",
    "ImportanceMetrics",
    "ImportanceScorer",
    "ContentAnalyzer",
    "DEFAULT_FEEDBACK_WEIGHTS",
    # Legacy Manager
    "TieredMemoryManager",
    "ShortTermStore",
    "WorkingStore",
]
