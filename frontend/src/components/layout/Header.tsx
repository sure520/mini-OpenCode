"use client";

import { useChat } from "@/contexts/ChatContext";
import { usePanel } from "@/contexts/PanelContext";
import { PanelLeftClose, PanelLeftOpen, MessageSquare, MessageSquareOff } from "lucide-react";

const STATUS_CONFIG = {
  idle: {
    color: "var(--color-success)",
    label: "Idle",
    animation: "none",
  },
  thinking: {
    color: "var(--color-accent)",
    label: "Thinking",
    animation: "breathe 2s ease-in-out infinite",
  },
  executing: {
    color: "var(--color-primary)",
    label: "Executing",
    animation: "breathe 1.2s ease-in-out infinite",
  },
  error: {
    color: "var(--color-error)",
    label: "Error",
    animation: "none",
  },
} as const;

export default function Header() {
  const { state: chatState } = useChat();
  const { state: panelState, dispatch: panelDispatch } = usePanel();

  const statusCfg = STATUS_CONFIG[chatState.agentStatus];

  return (
    <header
      style={{
        background: "var(--color-surface-1)",
        borderBottom: "none",
        flexShrink: 0,
      }}
    >
      {/* Main header row */}
      <div
        className="flex items-center justify-between px-4"
        style={{ height: "38px" }}
      >
        {/* Left: Logo + agent status */}
        <div className="flex items-center gap-3">
          {/* Logo */}
          <div className="flex items-center gap-2">
            <span
              style={{
                color: "var(--color-primary)",
                fontFamily: "var(--font-jetbrains-mono)",
                fontWeight: 700,
                fontSize: "15px",
              }}
            >
              ◉
            </span>
            <span
              style={{
                fontFamily: "var(--font-jetbrains-mono)",
                fontSize: "13px",
                fontWeight: 600,
                color: "var(--color-text-primary)",
              }}
            >
              mini-OpenCode
            </span>
          </div>

          {/* Separator */}
          <div
            style={{
              width: "1px",
              height: "16px",
              background: "var(--color-surface-3)",
            }}
          />

          {/* Agent status */}
          <div className="flex items-center gap-1.5">
            <span
              style={{
                display: "inline-block",
                width: "7px",
                height: "7px",
                borderRadius: "50%",
                background: statusCfg.color,
                animation: statusCfg.animation,
                flexShrink: 0,
              }}
            />
            <span
              style={{
                fontSize: "11px",
                color: "var(--color-text-secondary)",
                fontFamily: "var(--font-jetbrains-mono)",
              }}
            >
              Agent: {statusCfg.label}
            </span>
          </div>

          {/* Session ID */}
          {chatState.sessionId && (
            <>
              <div
                style={{
                  width: "1px",
                  height: "16px",
                  background: "var(--color-surface-3)",
                }}
              />
              <span
                style={{
                  fontSize: "11px",
                  color: "var(--color-text-muted)",
                  fontFamily: "var(--font-jetbrains-mono)",
                }}
              >
                Session: {chatState.sessionId.slice(0, 8)}
              </span>
            </>
          )}
        </div>

        {/* Right: Actions + shortcuts */}
        <div className="flex items-center gap-1">
          {/* Keyboard shortcut hints */}
          <span
            style={{
              fontSize: "10px",
              color: "var(--color-text-muted)",
              fontFamily: "var(--font-jetbrains-mono)",
              marginRight: "var(--spacing-sm)",
            }}
          >
            ⌨ Ctrl+B
          </span>

          {/* Toggle sidebar */}
          <button
            onClick={() => panelDispatch({ type: "TOGGLE_SIDEBAR" })}
            title="Toggle Sidebar (Ctrl+B)"
            style={{
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
              width: "28px",
              height: "28px",
              borderRadius: "var(--radius-sm)",
              background: "transparent",
              color: "var(--color-text-secondary)",
              border: "none",
              cursor: "pointer",
              transition: "var(--transition-fast)",
            }}
            onMouseEnter={(e) => {
              e.currentTarget.style.background = "var(--color-surface-2)";
              e.currentTarget.style.color = "var(--color-text-primary)";
            }}
            onMouseLeave={(e) => {
              e.currentTarget.style.background = "transparent";
              e.currentTarget.style.color = "var(--color-text-secondary)";
            }}
          >
            {panelState.sidebarCollapsed ? (
              <PanelLeftOpen size={15} />
            ) : (
              <PanelLeftClose size={15} />
            )}
          </button>

          {/* Toggle chat */}
          <button
            onClick={() => panelDispatch({ type: "TOGGLE_CHAT" })}
            title="Toggle Chat Panel"
            style={{
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
              width: "28px",
              height: "28px",
              borderRadius: "var(--radius-sm)",
              background: "transparent",
              color: "var(--color-text-secondary)",
              border: "none",
              cursor: "pointer",
              transition: "var(--transition-fast)",
            }}
            onMouseEnter={(e) => {
              e.currentTarget.style.background = "var(--color-surface-2)";
              e.currentTarget.style.color = "var(--color-text-primary)";
            }}
            onMouseLeave={(e) => {
              e.currentTarget.style.background = "transparent";
              e.currentTarget.style.color = "var(--color-text-secondary)";
            }}
          >
            {panelState.chatCollapsed ? (
              <MessageSquareOff size={15} />
            ) : (
              <MessageSquare size={15} />
            )}
          </button>
        </div>
      </div>

      {/* Brand line — 1px primary accent */}
      <div
        style={{
          height: "1px",
          background: `linear-gradient(90deg, var(--color-primary), var(--color-primary-dim), transparent)`,
        }}
      />
    </header>
  );
}
