"use client";

import { type ReactNode, useState } from "react";

interface TooltipProps {
  content: string;
  children: ReactNode;
  position?: "top" | "bottom" | "left" | "right";
}

export default function Tooltip({
  content,
  children,
  position = "top",
}: TooltipProps) {
  const [visible, setVisible] = useState(false);

  const positionStyles: Record<string, React.CSSProperties> = {
    top: {
      bottom: "calc(100% + 6px)",
      left: "50%",
      transform: "translateX(-50%)",
    },
    bottom: {
      top: "calc(100% + 6px)",
      left: "50%",
      transform: "translateX(-50%)",
    },
    left: {
      right: "calc(100% + 6px)",
      top: "50%",
      transform: "translateY(-50%)",
    },
    right: {
      left: "calc(100% + 6px)",
      top: "50%",
      transform: "translateY(-50%)",
    },
  };

  return (
    <div
      style={{ position: "relative", display: "inline-flex" }}
      onMouseEnter={() => setVisible(true)}
      onMouseLeave={() => setVisible(false)}
    >
      {children}
      <div
        style={{
          position: "absolute",
          ...positionStyles[position],
          padding: "4px 8px",
          borderRadius: "var(--radius-sm)",
          background: "var(--color-surface-3)",
          color: "var(--color-text-primary)",
          fontSize: "11px",
          fontFamily: "var(--font-dm-sans)",
          whiteSpace: "nowrap",
          pointerEvents: "none",
          opacity: visible ? 1 : 0,
          transition: "opacity var(--transition-fast)",
          zIndex: 50,
          boxShadow: "var(--shadow-elevated)",
        }}
      >
        {content}
      </div>
    </div>
  );
}
