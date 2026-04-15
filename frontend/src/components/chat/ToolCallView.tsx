"use client";

/** Tool call view component - displays a tool invocation in the chat. */
export default function ToolCallView({
  name,
  args,
  result,
}: {
  name: string;
  args: Record<string, unknown>;
  result?: string;
}) {
  return (
    <div className="my-2 rounded-lg border border-gray-700 bg-gray-900 p-3">
      {/* Tool name */}
      <div className="mb-1 flex items-center gap-2">
        <span className="rounded bg-yellow-900/50 px-1.5 py-0.5 text-xs font-mono text-yellow-400">
          {name}
        </span>
        <span className="text-xs text-gray-500">tool call</span>
      </div>

      {/* Arguments */}
      <pre className="overflow-auto text-xs text-gray-400">
        {JSON.stringify(args, null, 2)}
      </pre>

      {/* Result */}
      {result && (
        <div className="mt-2 border-t border-gray-700 pt-2">
          <div className="text-xs text-gray-500">Result:</div>
          <pre className="mt-1 max-h-40 overflow-auto text-xs text-gray-300">
            {result}
          </pre>
        </div>
      )}
    </div>
  );
}
