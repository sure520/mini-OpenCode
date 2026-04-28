"use client";

import { useEffect } from "react";
import { usePanel } from "@/contexts/PanelContext";
import Sidebar from "@/components/layout/Sidebar";
import Header from "@/components/layout/Header";
import CodeEditor from "@/components/editor/CodeEditor";
import ChatPanel from "@/components/chat/ChatPanel";
import ErrorBoundary from "@/components/common/ErrorBoundary";
import ResizablePanel from "@/components/layout/ResizablePanel";
import BottomPanel from "@/components/layout/BottomPanel";
import { useCopilotIntegration } from "@/hooks/useCopilotIntegration";
import { useFileActions } from "@/hooks/useFiles";
import { useTerminalActions } from "@/hooks/useTerminal";
import { useToolRenderers } from "@/hooks/useToolRenderers";
import { useAgentStatusTracker } from "@/hooks/useAgentStatusTracker";

export default function Home() {
  const { state: panelState, dispatch: panelDispatch } = usePanel();

  // Register CopilotKit integrations — context sharing + frontend actions
  useCopilotIntegration();
  useFileActions();
  useTerminalActions();
  useToolRenderers();

  // Agent status tracker component (renders nothing, syncs status to ChatContext)
  const AgentStatusTracker = useAgentStatusTracker();

  // Keyboard shortcuts
  useEffect(() => {
    function handleKeyDown(e: KeyboardEvent) {
      // Ctrl+B — toggle sidebar
      if (e.ctrlKey && e.key === "b") {
        e.preventDefault();
        panelDispatch({ type: "TOGGLE_SIDEBAR" });
      }
      // Ctrl+` — toggle bottom panel height (collapse/expand)
      if (e.ctrlKey && e.key === "`") {
        e.preventDefault();
        panelDispatch({
          type: "SET_BOTTOM_HEIGHT",
          height: panelState.bottomPanelHeight <= 150 ? 280 : 150,
        });
      }
    }
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [panelDispatch, panelState.bottomPanelHeight]);

  return (
    <div
      className="flex h-screen overflow-hidden"
      style={{ background: "var(--color-surface-0)" }}
    >
      {/* Left Sidebar */}
      <Sidebar />

      {/* Main content area */}
      <div className="flex flex-1 flex-col overflow-hidden min-w-0">
        {/* Header */}
        <Header />

        {/* Upper area: Editor + Chat */}
        <div className="flex flex-1 overflow-hidden min-h-0">
          {/* Editor */}
          <div className="flex-1 overflow-hidden min-w-0">
            <ErrorBoundary>
              <CodeEditor />
            </ErrorBoundary>
          </div>

          {/* Chat Panel — CopilotKit v2 CopilotChat */}
          {!panelState.chatCollapsed && (
            <div
              style={{
                width: "380px",
                minWidth: "320px",
                background: "var(--color-surface-1)",
                borderLeft: "1px solid var(--color-surface-3)",
              }}
              className="flex flex-col overflow-hidden"
            >
              <ErrorBoundary>
                <ChatPanel />
                <AgentStatusTracker />
              </ErrorBoundary>
            </div>
          )}
        </div>

        {/* Bottom Panel with resize */}
        <ResizablePanel
          height={panelState.bottomPanelHeight}
          onHeightChange={(h) =>
            panelDispatch({ type: "SET_BOTTOM_HEIGHT", height: h })
          }
          minHeight={150}
          maxHeight={600}
          defaultHeight={280}
        >
          <BottomPanel />
        </ResizablePanel>
      </div>
    </div>
  );
}
