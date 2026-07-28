"""Intent recognition — tool-call risk classification and request routing.

This package provides two complementary layers of intent understanding:

- :class:`~mini_opencode.agents.intent.tool_intent.ToolIntentClassifier`
  classifies an individual tool call into a safe/sensitive/dangerous
  category with an associated :class:`RiskLevel`, driving the permission
  guard middleware.
- :class:`~mini_opencode.agents.intent.request_router.RequestIntentRouter`
  routes an incoming user request to the most appropriate agent profile
  (coding/debugger/tester/manager) and flags whether planning is needed.
"""

from mini_opencode.agents.intent.request_router import (
    RequestIntentRouter,
    RouteDecision,
)
from mini_opencode.agents.intent.tool_intent import (
    IntentDecision,
    ToolIntentClassifier,
)

__all__ = [
    "IntentDecision",
    "ToolIntentClassifier",
    "RequestIntentRouter",
    "RouteDecision",
]
