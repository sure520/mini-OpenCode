"use client";

import { usePanel } from "@/contexts/PanelContext";
import TerminalView from "@/components/terminal/TerminalView";
import TodoPanel from "@/components/todo/TodoPanel";
import WorkflowPanel from "@/components/workflow/WorkflowPanel";
import { Terminal, ListTodo, GitBranch } from "lucide-react";

const TABS = [
  { id: "terminal" as const, label: "Terminal", icon: Terminal },
  { id: "todo" as const, label: "Todo", icon: ListTodo },
  { id: "workflow" as const, label: "Workflow", icon: GitBranch },
];

export default function BottomPanel() {
  const { state, dispatch } = usePanel();

  return (
    <div
      className="flex h-full flex-col"
      style={{ background: "var(--color-surface-1)" }}
    >
      {/* Tab headers */}
      <div
        className="flex items-center"
        style={{ borderBottom: "1px solid var(--color-surface-3)" }}
      >
        {TABS.map((tab) => {
          const Icon = tab.icon;
          const isActive = state.activeBottomTab === tab.id;
          return (
            <button
              key={tab.id}
              onClick={() => dispatch({ type: "SET_BOTTOM_TAB", tab: tab.id })}
              className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium"
              style={{
                color: isActive
                  ? "var(--color-primary)"
                  : "var(--color-text-muted)",
                background: "transparent",
                border: "none",
                borderBottomWidth: "2px",
                borderBottomStyle: "solid",
                borderBottomColor: isActive
                  ? "var(--color-primary)"
                  : "transparent",
                boxShadow: isActive
                  ? "0 2px 8px rgba(14, 165, 233, 0.25)"
                  : "none",
                cursor: "pointer",
                fontFamily: "var(--font-jetbrains-mono)",
                transition: "var(--transition-fast)",
              }}
              onMouseEnter={(e) => {
                if (!isActive)
                  e.currentTarget.style.color = "var(--color-text-secondary)";
              }}
              onMouseLeave={(e) => {
                if (!isActive)
                  e.currentTarget.style.color = "var(--color-text-muted)";
              }}
            >
              <Icon size={13} />
              {tab.label}
            </button>
          );
        })}
      </div>

      {/* Tab content */}
      <div className="flex-1 overflow-hidden">
        {state.activeBottomTab === "terminal" && <TerminalView />}
        {state.activeBottomTab === "todo" && <TodoPanel />}
        {state.activeBottomTab === "workflow" && <WorkflowPanel />}
      </div>
    </div>
  );
}
