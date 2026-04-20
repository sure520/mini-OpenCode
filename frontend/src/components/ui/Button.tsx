import type React from "react";

interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: "primary" | "ghost" | "danger";
  size?: "sm" | "md";
  icon?: React.ReactNode;
}

export default function Button({
  variant = "ghost",
  size = "md",
  icon,
  children,
  className,
  style,
  ...rest
}: ButtonProps) {
  const sizeStyles: React.CSSProperties =
    size === "sm"
      ? { padding: "4px 8px", fontSize: "11px" }
      : { padding: "6px 12px", fontSize: "12px" };

  const variantStyles: Record<string, React.CSSProperties> = {
    primary: {
      background: "var(--color-primary)",
      color: "var(--color-text-inverse)",
    },
    ghost: {
      background: "transparent",
      color: "var(--color-text-secondary)",
    },
    danger: {
      background: "transparent",
      color: "var(--color-error)",
    },
  };

  return (
    <button
      className={`inline-flex items-center justify-center gap-1.5 font-medium ${className ?? ""}`}
      style={{
        borderRadius: "var(--radius-sm)",
        border: "none",
        cursor: "pointer",
        transition: "var(--transition-fast)",
        fontFamily: "var(--font-dm-sans)",
        lineHeight: 1.4,
        whiteSpace: "nowrap",
        ...sizeStyles,
        ...variantStyles[variant],
        ...style,
      }}
      onMouseEnter={(e) => {
        const el = e.currentTarget;
        if (variant === "primary") {
          el.style.filter = "brightness(1.15)";
        } else if (variant === "ghost") {
          el.style.background = "var(--color-surface-2)";
          el.style.color = "var(--color-text-primary)";
        } else if (variant === "danger") {
          el.style.background = "rgba(239, 68, 68, 0.1)";
        }
      }}
      onMouseLeave={(e) => {
        const el = e.currentTarget;
        if (variant === "primary") {
          el.style.filter = "none";
        } else if (variant === "ghost") {
          el.style.background = "transparent";
          el.style.color = "var(--color-text-secondary)";
        } else if (variant === "danger") {
          el.style.background = "transparent";
        }
      }}
      {...rest}
    >
      {icon && <span className="flex items-center">{icon}</span>}
      {children}
    </button>
  );
}
