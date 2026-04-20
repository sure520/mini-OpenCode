import type { ReactNode } from "react";

interface EmptyStateProps {
  icon?: ReactNode;
  title: string;
  description?: string;
}

export default function EmptyState({ icon, title, description }: EmptyStateProps) {
  return (
    <div className="flex flex-col items-center justify-center gap-2 p-8">
      {icon && (
        <div style={{ color: "var(--color-text-muted)", fontSize: "32px" }}>
          {icon}
        </div>
      )}
      <span
        style={{
          color: "var(--color-text-muted)",
          fontSize: "14px",
          fontWeight: 500,
        }}
      >
        {title}
      </span>
      {description && (
        <span
          style={{
            color: "var(--color-text-muted)",
            fontSize: "12px",
            opacity: 0.7,
            textAlign: "center",
            maxWidth: "280px",
          }}
        >
          {description}
        </span>
      )}
    </div>
  );
}
