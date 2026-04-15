"use client";

/** Todo panel component for task management. */
export interface TodoItem {
  id: string;
  content: string;
  status: "pending" | "in_progress" | "completed";
}

export default function TodoPanel() {
  // Placeholder - will be connected to CopilotKit actions
  const todos: TodoItem[] = [];

  return (
    <div className="flex h-full flex-col bg-gray-950 p-3">
      <h3 className="mb-2 text-xs font-semibold uppercase text-gray-500">
        Tasks
      </h3>
      {todos.length === 0 ? (
        <p className="text-xs text-gray-600">No tasks yet</p>
      ) : (
        <ul className="space-y-1">
          {todos.map((todo) => (
            <li key={todo.id} className="flex items-center gap-2 text-sm">
              <span
                className={
                  todo.status === "completed"
                    ? "text-green-400"
                    : todo.status === "in_progress"
                    ? "text-yellow-400"
                    : "text-gray-500"
                }
              >
                {todo.status === "completed" ? "v" : todo.status === "in_progress" ? "..." : "o"}
              </span>
              <span className={todo.status === "completed" ? "line-through text-gray-500" : "text-gray-300"}>
                {todo.content}
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
