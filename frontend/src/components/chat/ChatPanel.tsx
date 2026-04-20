"use client";

/**
 * ChatPanel — Right-side AI chat panel built on CopilotKit v2 CopilotChat.
 *
 * Uses CopilotChat from @copilotkit/react-core/v2 which provides the full
 * chat UI including input, message list, suggestions, etc.
 *
 * Theming: v2 uses Tailwind-based `cpk:` utility classes internally.
 * We apply CSS variable overrides at the container level so that
 * CopilotKit's default palette blends with the project's design tokens.
 */

import { CopilotChat } from "@copilotkit/react-core/v2";
// v2 styles are imported once in app/layout.tsx via @copilotkit/react-core/v2/styles.css
import { useChat } from "@/contexts/ChatContext";
import type React from "react";

export default function ChatPanel() {
  const { state: chatState, dispatch: chatDispatch } = useChat();

  /**
   * CopilotKit v2 does not export a CopilotKitCSSProperties type
   * (that lives in the legacy @copilotkit/react-ui package).
   * v2 themes itself via cpk:-prefixed Tailwind classes; we still
   * set CSS custom properties on the container so any inherited
   * CopilotKit v1 CSS that leaks through will pick up project colours.
   */
  const themeOverrides: React.CSSProperties = {
    "--copilot-kit-primary-color": "var(--color-primary)",
    "--copilot-kit-contrast-color": "var(--color-text-inverse)",
    "--copilot-kit-background-color": "var(--color-surface-1)",
    "--copilot-kit-secondary-color": "var(--color-surface-2)",
    "--copilot-kit-secondary-contrast-color": "var(--color-text-primary)",
    "--copilot-kit-separator-color": "var(--color-surface-3)",
    "--copilot-kit-muted-color": "var(--color-text-muted)",
  } as React.CSSProperties;

  return (
    <div className="flex flex-col h-full" style={themeOverrides}>
      {/* ── Header with Agent selector ──────────────────── */}
      <div
        className="flex items-center justify-between px-3 py-2"
        style={{ borderBottom: "1px solid var(--color-surface-3)" }}
      >
        <span
          style={{
            fontSize: "12px",
            fontWeight: 600,
            color: "var(--color-text-primary)",
            fontFamily: "var(--font-jetbrains-mono)",
          }}
        >
          AI Assistant
        </span>

        {/* Agent selector */}
        <select
          value={chatState.activeAgent}
          onChange={(e) =>
            chatDispatch({
              type: "SET_ACTIVE_AGENT",
              agent: e.target.value as "coding_agent" | "workflow_agent",
            })
          }
          style={{
            fontSize: "11px",
            background: "var(--color-surface-2)",
            color: "var(--color-text-secondary)",
            border: "1px solid var(--color-surface-3)",
            borderRadius: "var(--radius-sm)",
            padding: "2px 6px",
            outline: "none",
            cursor: "pointer",
          }}
        >
          <option value="coding_agent">Coding Agent</option>
          <option value="workflow_agent">Workflow Agent</option>
        </select>
      </div>

      {/* ── CopilotChat body ───────────────────────────── */}
      <div className="flex-1 overflow-hidden">
        <CopilotChat
          labels={{
            chatInputPlaceholder: "Ask me anything about your code…",
          }}
          className="h-full"
        />
      </div>
    </div>
  );
}
