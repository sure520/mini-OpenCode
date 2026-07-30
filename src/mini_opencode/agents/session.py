"""AgentSession — per-session runtime container.

Separates an agent's *runtime* (memory manager, context pipeline, token
tracking, security governor, session id) from its *static definition*
(:class:`mini_opencode.agents.profile.AgentProfile`). One profile can back
many isolated runtime sessions.

The memory-manager and governor factories used to live in ``coding_agent``;
they are consolidated here so the runtime wiring has a single home.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any

from mini_opencode import project
from mini_opencode.config import get_config_section
from mini_opencode.logging_config import get_agent_logger
from mini_opencode.services.memory.local_store import LocalMemoryProvider
from mini_opencode.services.memory.manager import MemoryManager
from mini_opencode.services.memory.mem0_provider import Mem0Provider
from mini_opencode.services.memory.store import MemoryStore
from mini_opencode.services.token_tracker import TokenTracker, get_token_tracker
from mini_opencode.tools.mcp.governor import SecurityGovernor

if TYPE_CHECKING:
    from mini_opencode.agents.profile import AgentProfile

log = get_agent_logger()


class AgentSession:
    """Runtime container bound to a single agent session.

    Attributes:
        session_id: Session identifier (empty string if unset).
        profile: The static profile backing this session.
        memory_manager: Orchestrator for memory providers.
        token_tracker: Session token/cost tracker (shared singleton).
        governor: Security governor for tool-call validation/audit.
        context_pipeline: Context-management pipeline. Wired in the
            context-management phase; ``None`` until then.
    """

    def __init__(
        self,
        *,
        session_id: str,
        profile: "AgentProfile",
        memory_manager: MemoryManager,
        token_tracker: TokenTracker,
        governor: SecurityGovernor,
        context_pipeline: Any | None = None,
    ) -> None:
        self.session_id = session_id
        self.profile = profile
        self.memory_manager = memory_manager
        self.token_tracker = token_tracker
        self.governor = governor
        self.context_pipeline = context_pipeline

    @classmethod
    def create(
        cls,
        profile: "AgentProfile",
        *,
        session_id: str = "",
        memory_manager: MemoryManager | None = None,
    ) -> "AgentSession":
        """Build a runtime session for ``profile``.

        Args:
            profile: The static profile to bind.
            session_id: Optional session identifier.
            memory_manager: Pre-built memory manager. If ``None``, a default
                one is created (builtin file store + Mem0 or local fallback).

        Returns:
            A configured :class:`AgentSession`.
        """
        mm = memory_manager if memory_manager is not None else build_memory_manager()
        return cls(
            session_id=session_id,
            profile=profile,
            memory_manager=mm,
            token_tracker=get_token_tracker(),
            governor=build_governor(),
        )


def build_memory_manager() -> MemoryManager:
    """Create and configure a :class:`MemoryManager` with providers.

    Registration strategy:
        1. Always register builtin ``MemoryStore`` (file-based).
        2. Optionally register ``AgentsMdProvider``（零依赖文件级记忆，
           由 ``memory.agents_md.enabled`` 开关，opt-in，默认关闭：避免
           既有用户升级后 AGENTS.md 被静默注入 system prompt）。
        3. Register ONE external provider: Mem0 if available, else the
           local SQLite FTS5 provider.

    Returns:
        The configured memory manager.
    """
    manager = MemoryManager()

    memory_dir = Path(project.root_dir) / ".mini-opencode" / "memory"
    builtin = MemoryStore(storage_dir=memory_dir)
    manager.add_provider(builtin)

    agents_md_cfg = get_config_section(["memory", "agents_md", "enabled"])
    if bool(agents_md_cfg):
        from mini_opencode.backends import get_default_backend
        from mini_opencode.services.memory.agents_md_provider import (
            AgentsMdProvider,
            default_agents_md_paths,
        )

        manager.add_provider(
            AgentsMdProvider(
                backend=get_default_backend(),
                search_paths=default_agents_md_paths(str(project.root_dir)),
            )
        )
        log.info("memory_provider_registered", provider="agents_md")

    memory_user_id = get_config_section(["memory", "user_id"])
    memory_user_id = memory_user_id if isinstance(memory_user_id, str) else "default"

    mem0 = Mem0Provider(user_id=memory_user_id)
    if mem0.is_available():
        manager.add_provider(mem0)
        log.info("memory_provider_registered", provider="mem0")
    else:
        db_path = memory_dir / "memories.db"
        local = LocalMemoryProvider(db_path=db_path, user_id=memory_user_id)
        manager.add_provider(local)
        log.info("memory_provider_registered", provider="local (mem0 unavailable)")

    return manager


def build_governor() -> SecurityGovernor:
    """Create a :class:`SecurityGovernor` for builtin tool-call validation.

    Uses the audit-log directory from ``tools.mcp_security.audit_log_dir``
    when configured. Tool policies are resolved lazily by the governor on
    first ``validate_call`` (see :func:`create_default_policy`).

    Returns:
        A configured security governor.
    """
    audit_dir = get_config_section(["tools", "mcp_security", "audit_log_dir"])
    audit_dir = audit_dir if isinstance(audit_dir, str) else ".logs/mcp_audit"
    return SecurityGovernor(audit_log_dir=audit_dir)
