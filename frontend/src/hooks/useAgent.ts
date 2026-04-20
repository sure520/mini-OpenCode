"use client";

import { useChat } from "@/contexts/ChatContext";

/** Hook to track agent status from ChatContext. */
export function useAgentStatus() {
  const { state } = useChat();
  return {
    status: state.agentStatus,
    isRunning:
      state.agentStatus === "thinking" || state.agentStatus === "executing",
    activeAgent: state.activeAgent,
  };
}
