import type { ReactNode } from "react";

interface BadgeProps {
  variant?: "default" | "success" | "warning" | "error" | "info";
  children: ReactNode;
}

const VARIANT_STYLES: Record<
  string,
  { background: string; color: string }
> = {
  default: {
    background: "rgba(148, 163, 184, 0.12)",
    color: "var(--color-text-secondary)",
  },
  success: {
    background: "rgba(34, 197, 94, 0.12)",
    color: "var(--color-success)",
  },
  warning: {
    background: "rgba(234, 179, 8, 0.12)",
    color: "var(--color-warning)",
  },
  error: {
    background: "rgba(239, 68, 68, 0.12)",
    color: "var(--color-error)",
  },
  info: {
    background: "rgba(59, 130, 246, 0.12)",
    color: "var(--color-info)",
  },
};

export default function Badge({ variant = "default", children }: BadgeProps) {
  const vs = VARIANT_STYLES[variant];
  return (
    <span
      style={{
        display: "inline-flex",
        alignItems: "center",
        padding: "2px 8px",
        borderRadius: "var(--radius-sm)",
        fontSize: "10px",
        fontWeight: 600,
        fontFamily: "var(--font-jetbrains-mono)",
        letterSpacing: "0.03em",
        lineHeight: 1.6,
        background: vs.background,
        color: vs.color,
      }}
    >
      {children}
    </span>
  );
}
