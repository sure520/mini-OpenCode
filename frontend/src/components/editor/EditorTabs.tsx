"use client";

import { useEditor } from "@/contexts/EditorContext";
import { X } from "lucide-react";

export default function EditorTabs() {
  const { state, dispatch } = useEditor();

  const getFileName = (path: string) => {
    const parts = path.replace(/\\/g, "/").split("/");
    return parts[parts.length - 1];
  };

  return (
    <div
      className="flex items-center overflow-x-auto"
      style={{
        background: "var(--color-surface-1)",
        borderBottom: "1px solid var(--color-surface-3)",
        minHeight: "35px",
      }}
    >
      {state.openFiles.map((file) => {
        const isActive = file.path === state.activeFile;
        return (
          <div
            key={file.path}
            className="flex items-center gap-1 px-3 py-1.5 cursor-pointer shrink-0 group"
            style={{
              background: isActive ? "var(--color-surface-2)" : "transparent",
              borderBottom: isActive
                ? "2px solid var(--color-primary)"
                : "2px solid transparent",
              boxShadow: isActive
                ? "0 2px 8px rgba(14, 165, 233, 0.2)"
                : "none",
              color: isActive
                ? "var(--color-text-primary)"
                : "var(--color-text-muted)",
              fontSize: "12px",
              fontFamily: "var(--font-dm-sans)",
              transition: "var(--transition-fast)",
            }}
            onClick={() => dispatch({ type: "SET_ACTIVE_FILE", path: file.path })}
          >
            {file.modified && (
              <span style={{ color: "var(--color-accent)", fontSize: "8px" }}>
                ●
              </span>
            )}
            <span>{getFileName(file.path)}</span>
            <button
              className="opacity-0 group-hover:opacity-100 ml-1"
              style={{
                transition: "var(--transition-fast)",
                color: "var(--color-text-muted)",
                padding: "2px",
                background: "transparent",
                border: "none",
                cursor: "pointer",
                display: "flex",
                alignItems: "center",
                justifyContent: "center",
                width: "18px",
                height: "18px",
                borderRadius: "50%",
              }}
              onClick={(e) => {
                e.stopPropagation();
                dispatch({ type: "CLOSE_FILE", path: file.path });
              }}
              onMouseEnter={(e) => {
                e.currentTarget.style.color = "var(--color-error)";
                e.currentTarget.style.background = "rgba(239, 68, 68, 0.1)";
              }}
              onMouseLeave={(e) => {
                e.currentTarget.style.color = "var(--color-text-muted)";
                e.currentTarget.style.background = "transparent";
              }}
            >
              <X size={11} />
            </button>
          </div>
        );
      })}
    </div>
  );
}
