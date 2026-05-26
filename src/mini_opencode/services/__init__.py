"""Services module for mini-OpenCode."""

from .agent_service import AgentService
from .memory_service import MemoryService
from .message_processor import MessageProcessor, get_message_processor
from .message_service import MessageService
from .model_gateway import ModelGateway, get_model_gateway
from .tool_service import ToolService

# Tiered memory system
from .memory import (
    CATEGORY_IMPORTANCE_SCORES,
    ContentAnalyzer,
    DecayCalculator,
    FeedbackEvent,
    FeedbackSignal,
    ImportanceMetrics,
    ImportanceScorer,
    LongTermMemory,
    Memory,
    MemoryCategory,
    MemorySearchResult,
    MemoryTier,
    ShortTermMemory,
    ShortTermStore,
    TieredMemoryConfig,
    TieredMemoryManager,
    WorkingMemory,
    WorkingStore,
    calculate_access_boost,
    calculate_relevance_score,
    calculate_time_decay,
    get_decay_tier,
)

__all__ = [
    # Legacy services
    'AgentService',
    'MemoryService',
    'MessageProcessor',
    'MessageService',
    'ModelGateway',
    'ToolService',
    'get_message_processor',
    'get_model_gateway',
    # Tiered memory types
    'Memory',
    'MemoryTier',
    'MemoryCategory',
    'ShortTermMemory',
    'WorkingMemory',
    'LongTermMemory',
    'MemorySearchResult',
    'TieredMemoryConfig',
    'CATEGORY_IMPORTANCE_SCORES',
    # Tiered memory decay
    'calculate_time_decay',
    'calculate_access_boost',
    'calculate_relevance_score',
    'get_decay_tier',
    'DecayCalculator',
    # Tiered memory importance
    'FeedbackSignal',
    'FeedbackEvent',
    'ImportanceMetrics',
    'ImportanceScorer',
    'ContentAnalyzer',
    # Tiered memory manager
    'TieredMemoryManager',
    'ShortTermStore',
    'WorkingStore',
]
