"use client";

import { usePanel } from "@/contexts/PanelContext";
import FileTree from "@/components/layout/FileTree";

export default function Sidebar() {
  const { state } = usePanel();

  return (
    <aside
      className="flex flex-col overflow-hidden"
      style={{
        width: state.sidebarCollapsed ? "0px" : "240px",
        minWidth: state.sidebarCollapsed ? "0px" : "240px",
        background: "var(--color-surface-1)",
        borderRight: state.sidebarCollapsed ? "none" : "1px solid var(--color-surface-3)",
        transition: `width var(--transition-slow), min-width var(--transition-slow)`,
      }}
    >
      {/* Top: Project logo / name */}
      <div
        className="flex items-center gap-2 px-3 py-3"
        style={{ borderBottom: "1px solid var(--color-surface-3)" }}
      >
        <span
          style={{
            color: "var(--color-primary)",
            fontFamily: "var(--font-jetbrains-mono)",
            fontWeight: 700,
            fontSize: "14px",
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
            whiteSpace: "nowrap",
          }}
        >
          mini-OpenCode
        </span>
      </div>

      {/* Middle: File tree */}
      <div className="flex-1 overflow-auto px-1 py-2">
        <div className="px-2 mb-1">
          <span
            style={{
              fontSize: "11px",
              fontWeight: 600,
              textTransform: "uppercase",
              letterSpacing: "0.05em",
              color: "var(--color-text-muted)",
            }}
          >
            File Explorer
          </span>
        </div>
        <FileTree />
      </div>

      {/* Bottom: Session list placeholder */}
      <div
        className="px-3 py-2"
        style={{ borderTop: "1px solid var(--color-surface-3)" }}
      >
        <span
          style={{
            fontSize: "11px",
            fontWeight: 600,
            textTransform: "uppercase",
            letterSpacing: "0.05em",
            color: "var(--color-text-muted)",
          }}
        >
          Sessions
        </span>
        <div
          className="mt-2 flex items-center justify-center rounded"
          style={{
            height: "48px",
            border: "1px dashed var(--color-surface-3)",
          }}
        >
          <span style={{ fontSize: "11px", color: "var(--color-text-muted)" }}>
            Session list placeholder
          </span>
        </div>
      </div>
    </aside>
  );
}
