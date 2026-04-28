"use client";

/**
 * useAgentStatusTracker — Sync CopilotKit agent run status to ChatContext.
 *
 * Subscribes to the active agent's run lifecycle events and updates
 * the ChatContext agentStatus so the Header and other components
 * can reflect "thinking" / "executing" / "idle" in real-time.
 *
 * Note: useAgent may throw if no agent is registered yet.
 * We wrap it in a separate component so the error boundary
 * can catch it gracefully.
 */

import { useEffect } from "react";
import { useAgent } from "@copilotkit/react-core/v2";
import { useChat } from "@/contexts/ChatContext";

function AgentStatusInner() {
  // Explicitly use the "coding_agent" configured in layout.tsx
  const { agent } = useAgent({ agentId: "coding_agent" });
  const { dispatch } = useChat();

  useEffect(() => {
    if (!agent) return;

    const { unsubscribe } = agent.subscribe({
      onRunStartedEvent: () => {
        dispatch({ type: "SET_AGENT_STATUS", status: "thinking" });
      },
      onToolCallStartEvent: () => {
        dispatch({ type: "SET_AGENT_STATUS", status: "executing" });
      },
      onRunFinishedEvent: () => {
        dispatch({ type: "SET_AGENT_STATUS", status: "idle" });
      },
      onRunErrorEvent: () => {
        dispatch({ type: "SET_AGENT_STATUS", status: "error" });
      },
    });

    return unsubscribe;
  }, [agent, dispatch]);

  return null;
}

/**
 * Safe wrapper that handles the case where useAgent
 * is not yet available (no agent connected).
 */
export function useAgentStatusTracker() {
  // We need to call useAgent unconditionally to follow React hooks rules.
  // If it throws, the ErrorBoundary in the parent will catch it.
  // Instead, we use a try-catch approach at the component level.
  // For simplicity, we export AgentStatusInner as a component
  // that should be wrapped in an ErrorBoundary.
  return AgentStatusInner;
}
