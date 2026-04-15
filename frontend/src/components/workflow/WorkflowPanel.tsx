"use client";

import { useState } from "react";

/** Workflow status phase. */
type Phase = "idle" | "planning" | "coding" | "testing" | "fixing" | "completed";

/** Subtask in a workflow. */
interface SubTask {
  task_id: string;
  task_type: string;
  description: string;
  status: string;
}

/** Workflow panel showing multi-agent DAG progress. */
export default function WorkflowPanel() {
  const [phase, setPhase] = useState<Phase>("idle");
  const [subtasks, setSubtasks] = useState<SubTask[]>([]);
  const [iteration, setIteration] = useState(0);

  const phases: { key: Phase; label: string }[] = [
    { key: "planning", label: "Plan" },
    { key: "coding", label: "Code" },
    { key: "testing", label: "Test" },
    { key: "fixing", label: "Fix" },
    { key: "completed", label: "Done" },
  ];

  if (phase === "idle") {
    return (
      <div className="flex h-full items-center justify-center bg-gray-950 p-4">
        <p className="text-xs text-gray-600">
          No workflow running. Switch to workflow mode to see the DAG progress.
        </p>
      </div>
    );
  }

  return (
    <div className="flex h-full flex-col bg-gray-950 p-3">
      {/* Phase progress */}
      <div className="mb-3 flex items-center gap-1">
        {phases.map((p, i) => (
          <div key={p.key} className="flex items-center gap-1">
            <div
              className={`rounded px-2 py-0.5 text-xs ${
                phase === p.key
                  ? "bg-blue-600 text-white"
                  : phases.findIndex((x) => x.key === phase) > i
                  ? "bg-green-800 text-green-300"
                  : "bg-gray-800 text-gray-500"
              }`}
            >
              {p.label}
            </div>
            {i < phases.length - 1 && (
              <span className="text-gray-700">-&gt;</span>
            )}
          </div>
        ))}
      </div>

      {/* Iteration info */}
      {iteration > 0 && (
        <p className="mb-2 text-xs text-gray-500">
          Fix iteration: {iteration}/3
        </p>
      )}

      {/* Subtask list */}
      {subtasks.length > 0 && (
        <div className="flex-1 overflow-auto">
          {subtasks.map((task) => (
            <div key={task.task_id} className="flex items-center gap-2 py-0.5 text-xs">
              <span
                className={
                  task.status === "completed"
                    ? "text-green-400"
                    : task.status === "failed"
                    ? "text-red-400"
                    : "text-yellow-400"
                }
              >
                [{task.status}]
              </span>
              <span className="text-gray-400">{task.task_type}:</span>
              <span className="text-gray-300">{task.description}</span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
