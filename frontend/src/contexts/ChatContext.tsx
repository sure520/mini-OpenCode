"use client";

import {
  createContext,
  useContext,
  useReducer,
  type Dispatch,
  type ReactNode,
} from "react";

// ── Types ──────────────────────────────────────────────

export interface WorkflowStep {
  name: string;
  status: "pending" | "running" | "completed" | "failed";
}

export interface WorkflowState {
  phase: string;
  steps: WorkflowStep[];
  iteration: number;
  maxIterations: number;
  subtasks: Array<{
    id: string;
    type: string;
    description: string;
    status: string;
  }>;
}

export interface ChatState {
  agentStatus: "idle" | "thinking" | "executing" | "error";
  activeAgent: "coding_agent" | "workflow_agent";
  sessionId: string | null;
  workflowState: WorkflowState | null;
}

export type ChatAction =
  | { type: "SET_AGENT_STATUS"; status: ChatState["agentStatus"] }
  | { type: "SET_ACTIVE_AGENT"; agent: ChatState["activeAgent"] }
  | { type: "SET_SESSION_ID"; sessionId: string | null }
  | { type: "UPDATE_WORKFLOW_STATE"; payload: WorkflowState | null };

// ── Reducer ────────────────────────────────────────────

const initialState: ChatState = {
  agentStatus: "idle",
  activeAgent: "coding_agent",
  sessionId: null,
  workflowState: null,
};

function chatReducer(state: ChatState, action: ChatAction): ChatState {
  switch (action.type) {
    case "SET_AGENT_STATUS":
      return { ...state, agentStatus: action.status };
    case "SET_ACTIVE_AGENT":
      return { ...state, activeAgent: action.agent };
    case "SET_SESSION_ID":
      return { ...state, sessionId: action.sessionId };
    case "UPDATE_WORKFLOW_STATE":
      return { ...state, workflowState: action.payload };
    default:
      return state;
  }
}

// ── Context ────────────────────────────────────────────

interface ChatContextValue {
  state: ChatState;
  dispatch: Dispatch<ChatAction>;
}

const ChatContext = createContext<ChatContextValue | null>(null);

export function ChatProvider({ children }: { children: ReactNode }) {
  const [state, dispatch] = useReducer(chatReducer, initialState);
  return (
    <ChatContext.Provider value={{ state, dispatch }}>
      {children}
    </ChatContext.Provider>
  );
}

export function useChat(): ChatContextValue {
  const ctx = useContext(ChatContext);
  if (!ctx) {
    throw new Error("useChat must be used within a ChatProvider");
  }
  return ctx;
}
