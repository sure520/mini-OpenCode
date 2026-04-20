"use client";

import { useChat, type WorkflowStep } from "@/contexts/ChatContext";
import {
  ChevronRight,
  CheckCircle2,
  XCircle,
  Circle,
  Loader2,
} from "lucide-react";
import EmptyState from "@/components/common/EmptyState";

const PHASES = [
  { key: "planning", label: "Plan" },
  { key: "coding", label: "Code" },
  { key: "testing", label: "Test" },
  { key: "fixing", label: "Fix" },
  { key: "completed", label: "Done" },
];

function StepStatusIcon({ status }: { status: WorkflowStep["status"] }) {
  switch (status) {
    case "completed":
      return (
        <CheckCircle2
          size={14}
          style={{ color: "var(--color-success)", flexShrink: 0 }}
        />
      );
    case "failed":
      return (
        <XCircle
          size={14}
          style={{ color: "var(--color-error)", flexShrink: 0 }}
        />
      );
    case "running":
      return (
        <Loader2
          size={14}
          className="animate-spin"
          style={{ color: "var(--color-primary)", flexShrink: 0 }}
        />
      );
    default:
      return (
        <Circle
          size={14}
          style={{ color: "var(--color-text-muted)", flexShrink: 0 }}
        />
      );
  }
}

function getPhaseStatus(
  phaseKey: string,
  currentPhase: string,
  steps: WorkflowStep[]
): "pending" | "running" | "completed" | "failed" {
  // Check if any step matches this phase
  const phaseStep = steps.find(
    (s) => s.name.toLowerCase().includes(phaseKey) || phaseKey.includes(s.name.toLowerCase())
  );
  if (phaseStep) return phaseStep.status;

  const phaseIndex = PHASES.findIndex((p) => p.key === phaseKey);
  const currentIndex = PHASES.findIndex((p) => p.key === currentPhase);

  if (currentPhase === phaseKey) return "running";
  if (phaseIndex < currentIndex) return "completed";
  return "pending";
}

function phaseColor(status: string): string {
  switch (status) {
    case "completed":
      return "var(--color-success)";
    case "failed":
      return "var(--color-error)";
    case "running":
      return "var(--color-primary)";
    default:
      return "var(--color-text-muted)";
  }
}

export default function WorkflowPanel() {
  const { state } = useChat();
  const wf = state.workflowState;

  if (!wf) {
    return (
      <EmptyState
        title="No workflow running"
        description="Switch to workflow mode to see the DAG progress"
      />
    );
  }

  return (
    <div
      className="flex h-full flex-col p-3"
      style={{ background: "var(--color-surface-1)" }}
    >
      {/* Phase progress bar */}
      <div className="mb-3 flex items-center gap-0.5 flex-wrap">
        {PHASES.map((p, i) => {
          const status = getPhaseStatus(p.key, wf.phase, wf.steps);
          const color = phaseColor(status);
          const isRunning = status === "running";

          return (
            <div key={p.key} className="flex items-center gap-0.5">
              <div
                className="flex items-center gap-1 rounded px-2 py-0.5"
                style={{
                  background:
                    status === "running"
                      ? "rgba(14, 165, 233, 0.15)"
                      : status === "completed"
                        ? "rgba(34, 197, 94, 0.1)"
                        : status === "failed"
                          ? "rgba(239, 68, 68, 0.1)"
                          : "var(--color-surface-2)",
                  color: color,
                  fontSize: "11px",
                  fontWeight: 600,
                  fontFamily: "var(--font-jetbrains-mono)",
                  animation: isRunning
                    ? "pulse 2s cubic-bezier(0.4,0,0.6,1) infinite"
                    : "none",
                }}
              >
                {p.label}
              </div>
              {i < PHASES.length - 1 && (
                <ChevronRight
                  size={12}
                  style={{ color: "var(--color-text-muted)" }}
                />
              )}
            </div>
          );
        })}
      </div>

      {/* Iteration info */}
      {wf.iteration > 0 && (
        <p
          className="mb-2"
          style={{
            fontSize: "11px",
            color: "var(--color-text-muted)",
            fontFamily: "var(--font-jetbrains-mono)",
          }}
        >
          Iteration: {wf.iteration}/{wf.maxIterations}
        </p>
      )}

      {/* Subtask list */}
      {wf.subtasks.length > 0 && (
        <div className="flex-1 overflow-auto">
          <p
            className="mb-1"
            style={{
              fontSize: "11px",
              fontWeight: 600,
              color: "var(--color-text-muted)",
              textTransform: "uppercase",
              letterSpacing: "0.05em",
            }}
          >
            Subtasks
          </p>
          {wf.subtasks.map((task) => (
            <div
              key={task.id}
              className="flex items-center gap-2 rounded px-2 py-1"
              style={{ fontSize: "12px" }}
            >
              <StepStatusIcon
                status={
                  (task.status as WorkflowStep["status"]) || "pending"
                }
              />
              <span
                style={{
                  color: "var(--color-text-muted)",
                  fontFamily: "var(--font-jetbrains-mono)",
                  fontSize: "11px",
                }}
              >
                {task.type}
              </span>
              <span style={{ color: "var(--color-text-secondary)" }}>
                {task.description}
              </span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
