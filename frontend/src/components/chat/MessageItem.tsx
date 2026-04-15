"use client";

/** Message item component for chat messages. */
export interface MessageData {
  id: string;
  role: "user" | "assistant" | "tool";
  content: string;
  toolCalls?: { name: string; args: Record<string, unknown> }[];
}

export default function MessageItem({ message }: { message: MessageData }) {
  return (
    <div
      className={`mb-3 rounded-lg p-3 ${
        message.role === "user"
          ? "bg-blue-900/30 ml-8"
          : message.role === "tool"
          ? "bg-gray-800/50 mr-8"
          : "bg-gray-800/30 mr-8"
      }`}
    >
      {/* Role label */}
      <div className="mb-1 text-xs font-medium text-gray-500">
        {message.role === "user"
          ? "You"
          : message.role === "tool"
          ? "Tool"
          : "Assistant"}
      </div>

      {/* Content */}
      <div className="whitespace-pre-wrap text-sm text-gray-300">
        {message.content}
      </div>

      {/* Tool calls */}
      {message.toolCalls && message.toolCalls.length > 0 && (
        <div className="mt-2 space-y-1">
          {message.toolCalls.map((tc, i) => (
            <div key={i} className="rounded bg-gray-900 p-2 text-xs">
              <span className="font-mono text-yellow-400">{tc.name}</span>
              <pre className="mt-1 text-gray-500">
                {JSON.stringify(tc.args, null, 2)}
              </pre>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
