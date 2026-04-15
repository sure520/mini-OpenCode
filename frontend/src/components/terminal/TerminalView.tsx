"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { TerminalClient, type TerminalMessage, type ConnectionState } from "@/lib/ws";

/** Terminal view component using WebSocket.
 *
 * When the backend is unavailable, displays a friendly message
 * instead of flooding the console with errors.
 */
export default function TerminalView() {
  const terminalRef = useRef<HTMLDivElement>(null);
  const [output, setOutput] = useState<string>("$ Welcome to mini-OpenCode terminal\n");
  const [input, setInput] = useState("");
  const [connectionState, setConnectionState] = useState<ConnectionState>("disconnected");
  const clientRef = useRef<TerminalClient | null>(null);

  const handleMessage = useCallback((msg: TerminalMessage) => {
    if (msg.type === "output") {
      setOutput((prev) => {
        let next = prev;
        if (msg.stdout) next += msg.stdout;
        if (msg.stderr) next += msg.stderr;
        if (!msg.stdout && !msg.stderr) next += "\n";
        return next;
      });
    } else if (msg.type === "error") {
      setOutput((prev) => prev + `\nError: ${msg.message}\n`);
    }
  }, []);

  useEffect(() => {
    const client = new TerminalClient();
    clientRef.current = client;

    client.connect(handleMessage, undefined, setConnectionState);

    return () => {
      client.disconnect();
    };
  }, [handleMessage]);

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!input.trim()) return;

    setOutput((prev) => prev + `$ ${input}\n`);
    clientRef.current?.execute(input);
    setInput("");
  };

  const handleRetry = () => {
    clientRef.current?.resetReconnect();
  };

  const statusColor =
    connectionState === "connected"
      ? "bg-green-500"
      : connectionState === "connecting"
        ? "bg-yellow-500 animate-pulse"
        : connectionState === "failed"
          ? "bg-red-500"
          : "bg-gray-500";

  const statusText =
    connectionState === "connected"
      ? "Connected"
      : connectionState === "connecting"
        ? "Connecting..."
        : connectionState === "failed"
          ? "Backend unavailable"
          : "Disconnected";

  return (
    <div className="flex h-full flex-col bg-gray-950 font-mono text-sm">
      {/* Status bar */}
      <div className="flex items-center justify-between border-b border-gray-800 px-3 py-1 text-xs text-gray-400">
        <div className="flex items-center gap-2">
          <span className={`inline-block h-2 w-2 rounded-full ${statusColor}`} />
          <span>{statusText}</span>
        </div>
        {connectionState === "failed" && (
          <button
            onClick={handleRetry}
            className="rounded bg-gray-700 px-2 py-0.5 text-gray-300 hover:bg-gray-600"
          >
            Retry
          </button>
        )}
      </div>

      {/* Terminal output */}
      <div ref={terminalRef} className="flex-1 overflow-auto p-3 whitespace-pre-wrap text-gray-300">
        {output}
        {connectionState === "failed" && (
          <div className="mt-2 text-yellow-400">
            {'\n'}⚠ Backend server is not running. Start it with: <code className="rounded bg-gray-800 px-1">make api</code>
          </div>
        )}
      </div>

      {/* Input line */}
      <form onSubmit={handleSubmit} className="flex items-center border-t border-gray-800 px-3 py-1">
        <span className="mr-2 text-green-400">$</span>
        <input
          type="text"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          className="flex-1 bg-transparent text-gray-200 outline-none"
          placeholder={connectionState === "connected" ? "Type a command..." : "Waiting for connection..."}
          disabled={connectionState !== "connected"}
        />
      </form>
    </div>
  );
}
