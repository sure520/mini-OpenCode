"""Backward-compatibility shim for the old subagents_workflow module.

All functionality has been migrated to the ``mini_opencode.agents.subagents``
package. This module re-exports the public API to avoid breaking existing
imports during the transition period.

.. deprecated::
    Import from ``mini_opencode.agents.subagents`` instead.
"""

# Re-export everything from the new subagents package
from mini_opencode.agents.subagents.builder import (  # noqa: F401
    MAX_FIX_ITERATIONS,
    _build_subagent_graph,
    _load_system_prompt,
    create_dispatch_tools,
    create_subagent_tools,
    write_plan_tool,
)
from mini_opencode.agents.subagents.registry import (  # noqa: F401
    AGENT_DESCRIPTIONS,
    SubagentSpec,
    get_subagent_specs,
)
from mini_opencode.agents.subagents.runner import (  # noqa: F401
    SubagentsWorkflowRunner,
)
from mini_opencode.agents.subagents.state import (  # noqa: F401
    SubagentName,
    SubagentsState,
)
from mini_opencode.agents.subagents.supervisor import (  # noqa: F401
    build_subagents_workflow,
    create_subagents_for_debug,
    question_handler,
)

# Legacy private function — now lives in platform_info module
from mini_opencode.platform_info import get_platform_info as _get_platform_info  # noqa: F401
