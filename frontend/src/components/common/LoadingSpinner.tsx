interface LoadingSpinnerProps {
  size?: "sm" | "md" | "lg";
}

const sizeMap = {
  sm: 16,
  md: 24,
  lg: 36,
};

export default function LoadingSpinner({ size = "md" }: LoadingSpinnerProps) {
  const px = sizeMap[size];
  return (
    <div
      style={{
        width: `${px}px`,
        height: `${px}px`,
        border: `2px solid var(--color-surface-3)`,
        borderTopColor: "var(--color-primary)",
        borderRadius: "50%",
        animation: "spin 0.8s linear infinite",
      }}
    />
  );
}
