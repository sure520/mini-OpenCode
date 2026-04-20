"use client";

import { useCallback, useRef } from "react";

interface ResizablePanelProps {
  height: number;
  onHeightChange: (height: number) => void;
  minHeight?: number;
  maxHeight?: number;
  defaultHeight?: number;
  children: React.ReactNode;
}

export default function ResizablePanel({
  height,
  onHeightChange,
  minHeight = 150,
  maxHeight = 600,
  defaultHeight = 280,
  children,
}: ResizablePanelProps) {
  const dragging = useRef(false);
  const startY = useRef(0);
  const startHeight = useRef(0);

  const onMouseDown = useCallback(
    (e: React.MouseEvent) => {
      e.preventDefault();
      dragging.current = true;
      startY.current = e.clientY;
      startHeight.current = height;

      const onMouseMove = (ev: MouseEvent) => {
        if (!dragging.current) return;
        // Dragging up increases height (startY > clientY)
        const delta = startY.current - ev.clientY;
        const newHeight = Math.min(maxHeight, Math.max(minHeight, startHeight.current + delta));
        onHeightChange(newHeight);
      };

      const onMouseUp = () => {
        dragging.current = false;
        document.removeEventListener("mousemove", onMouseMove);
        document.removeEventListener("mouseup", onMouseUp);
        document.body.style.cursor = "";
        document.body.style.userSelect = "";
      };

      document.body.style.cursor = "row-resize";
      document.body.style.userSelect = "none";
      document.addEventListener("mousemove", onMouseMove);
      document.addEventListener("mouseup", onMouseUp);
    },
    [height, minHeight, maxHeight, onHeightChange]
  );

  const onDoubleClick = useCallback(() => {
    onHeightChange(defaultHeight);
  }, [defaultHeight, onHeightChange]);

  return (
    <div className="flex flex-col" style={{ height: `${height}px`, flexShrink: 0 }}>
      {/* Drag handle */}
      <div
        onMouseDown={onMouseDown}
        onDoubleClick={onDoubleClick}
        style={{
          height: "4px",
          cursor: "row-resize",
          background: "linear-gradient(90deg, transparent, var(--color-surface-3), transparent)",
          transition: "background var(--transition-fast)",
        }}
        onMouseEnter={(e) => {
          (e.currentTarget as HTMLDivElement).style.background = "linear-gradient(90deg, transparent, var(--color-primary-dim), transparent)";
        }}
        onMouseLeave={(e) => {
          (e.currentTarget as HTMLDivElement).style.background = "linear-gradient(90deg, transparent, var(--color-surface-3), transparent)";
        }}
      />
      {/* Content */}
      <div className="flex-1 overflow-hidden">{children}</div>
    </div>
  );
}
