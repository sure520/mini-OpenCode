"use client";

import { useState } from "react";
import { useCopilotAction } from "@copilotkit/react-core";
import { Circle, RotateCw, CheckCircle2 } from "lucide-react";
import EmptyState from "@/components/common/EmptyState";

export interface TodoItem {
  id: string;
  content: string;
  status: "pending" | "in_progress" | "completed";
}

export default function TodoPanel() {
  const [todos, setTodos] = useState<TodoItem[]>([]);

  // AI can update the todo list via this action
  useCopilotAction({
    name: "update_todo",
    description: "Update the task list with new items or status changes",
    parameters: [
      {
        name: "todos",
        type: "object[]",
        description:
          "Array of todo items with id, content, and status fields",
        required: true,
      },
    ],
    handler: async ({ todos: newTodos }: { todos: TodoItem[] }) => {
      setTodos(
        newTodos.map((t) => ({
          id: t.id || crypto.randomUUID(),
          content: t.content,
          status: t.status || "pending",
        }))
      );
      return "Todo list updated";
    },
  });

  // Cycle through statuses on click
  const cycleStatus = (id: string) => {
    setTodos((prev) =>
      prev.map((t) => {
        if (t.id !== id) return t;
        const next = {
          pending: "in_progress",
          in_progress: "completed",
          completed: "pending",
        } as const;
        return { ...t, status: next[t.status] };
      })
    );
  };

  const StatusIcon = ({ status }: { status: TodoItem["status"] }) => {
    switch (status) {
      case "completed":
        return (
          <CheckCircle2
            size={14}
            style={{ color: "var(--color-success)", flexShrink: 0 }}
          />
        );
      case "in_progress":
        return (
          <RotateCw
            size={14}
            style={{ color: "var(--color-warning)", flexShrink: 0 }}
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
  };

  if (todos.length === 0) {
    return (
      <EmptyState
        title="No tasks"
        description="AI agent will add tasks here as it works"
      />
    );
  }

  return (
    <div className="h-full overflow-y-auto p-2">
      {todos.map((todo) => (
        <div
          key={todo.id}
          className="flex items-start gap-2 rounded px-2 py-1.5"
          style={{
            transition: "var(--transition-fast)",
            fontSize: "13px",
            color:
              todo.status === "completed"
                ? "var(--color-text-muted)"
                : "var(--color-text-primary)",
            textDecoration:
              todo.status === "completed" ? "line-through" : "none",
            cursor: "pointer",
          }}
          onClick={() => cycleStatus(todo.id)}
          onMouseEnter={(e) =>
            (e.currentTarget.style.background = "var(--color-surface-2)")
          }
          onMouseLeave={(e) =>
            (e.currentTarget.style.background = "transparent")
          }
        >
          <StatusIcon status={todo.status} />
          <span>{todo.content}</span>
        </div>
      ))}
    </div>
  );
}
