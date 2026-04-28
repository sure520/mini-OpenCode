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
 *
 * Toolbar fix: CopilotKit's default `shouldShowToolbar` logic checks
 * `isLatestAssistantMessage` by comparing the message id against the
 * *last* message in the array. When a ToolMessage follows an assistant
 * message (after a tool call completes), the assistant message is no
 * longer the last message, causing the toolbar (copy button) to appear
 * prematurely while the agent is still running. We override this via
 * the `children` render prop to check `!isRunning` instead.
 */

import { CopilotChat } from "@copilotkit/react-core/v2";
// v2 styles are imported once in app/layout.tsx via @copilotkit/react-core/v2/styles.css
import { useChat } from "@/contexts/ChatContext";
import type React from "react";

/**
 * Custom render prop for CopilotChatAssistantMessage.
 *
 * Fixes the premature toolbar (copy button) visibility during tool calls.
 * See module-level comment for the full explanation.
 *
 * eslint-disable-next-line @typescript-eslint/no-explicit-any -- slot render prop has complex internal types
 */
// eslint-disable-next-line @typescript-eslint/no-explicit-any
const assistantMessageChildren = (props: any) => {
  const {
    markdownRenderer,
    toolbar,
    toolCallsView,
    toolbarVisible,
    isRunning,
    message,
  }: {
    markdownRenderer: React.ReactNode;
    toolbar: React.ReactNode;
    toolCallsView: React.ReactNode;
    toolbarVisible: boolean;
    isRunning: boolean;
    message: { id: string; content?: string };
  } = props;

  // Override: hide toolbar while the agent is still running, regardless
  // of whether this message is the "latest" in the array (ToolMessages
  // can appear after assistant messages, breaking the default check).
  const showToolbar = toolbarVisible && !isRunning;

  return (
    <div
      data-copilotkit
      data-testid="copilot-assistant-message"
      className="copilotKitMessage copilotKitAssistantMessage"
      data-message-id={message.id}
    >
      <div className="cpk:prose cpk:max-w-full cpk:break-words cpk:dark:prose-invert">
        {markdownRenderer}
      </div>
      {toolCallsView}
      {showToolbar && toolbar}
    </div>
  );
};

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
          chatView={{
            messageView: {
              // eslint-disable-next-line @typescript-eslint/no-explicit-any
              assistantMessage: {
                children: assistantMessageChildren as any,
              },
            },
          }}
        />
      </div>
    </div>
  );
}
