"use client";

import {
  createContext,
  useContext,
  useReducer,
  type Dispatch,
  type ReactNode,
} from "react";

// ── Types ──────────────────────────────────────────────

export interface PanelState {
  activeBottomTab: "terminal" | "todo" | "workflow";
  sidebarCollapsed: boolean;
  chatCollapsed: boolean;
  bottomPanelHeight: number;
}

export type PanelAction =
  | { type: "SET_BOTTOM_TAB"; tab: PanelState["activeBottomTab"] }
  | { type: "TOGGLE_SIDEBAR" }
  | { type: "TOGGLE_CHAT" }
  | { type: "SET_BOTTOM_HEIGHT"; height: number };

// ── Reducer ────────────────────────────────────────────

const MIN_HEIGHT = 150;
const MAX_HEIGHT = 600;

const initialState: PanelState = {
  activeBottomTab: "terminal",
  sidebarCollapsed: false,
  chatCollapsed: false,
  bottomPanelHeight: 280,
};

function panelReducer(state: PanelState, action: PanelAction): PanelState {
  switch (action.type) {
    case "SET_BOTTOM_TAB":
      return { ...state, activeBottomTab: action.tab };
    case "TOGGLE_SIDEBAR":
      return { ...state, sidebarCollapsed: !state.sidebarCollapsed };
    case "TOGGLE_CHAT":
      return { ...state, chatCollapsed: !state.chatCollapsed };
    case "SET_BOTTOM_HEIGHT":
      return {
        ...state,
        bottomPanelHeight: Math.min(MAX_HEIGHT, Math.max(MIN_HEIGHT, action.height)),
      };
    default:
      return state;
  }
}

// ── Context ────────────────────────────────────────────

interface PanelContextValue {
  state: PanelState;
  dispatch: Dispatch<PanelAction>;
}

const PanelContext = createContext<PanelContextValue | null>(null);

export function PanelProvider({ children }: { children: ReactNode }) {
  const [state, dispatch] = useReducer(panelReducer, initialState);
  return (
    <PanelContext.Provider value={{ state, dispatch }}>
      {children}
    </PanelContext.Provider>
  );
}

export function usePanel(): PanelContextValue {
  const ctx = useContext(PanelContext);
  if (!ctx) {
    throw new Error("usePanel must be used within a PanelProvider");
  }
  return ctx;
}
