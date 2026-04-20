"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { useTerminal } from "@/contexts/TerminalContext";
import type { TerminalMessage } from "@/lib/ws";

/** Terminal view component using shared WebSocket client from TerminalContext. */
export default function TerminalView() {
  const terminalRef = useRef<HTMLDivElement>(null);
  const [output, setOutput] = useState<string>("$ Welcome to mini-OpenCode terminal\n");
  const [input, setInput] = useState("");
  const { client, connectionState } = useTerminal();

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

  // Subscribe to messages from the shared client
  useEffect(() => {
    const unsubscribe = client.subscribe(handleMessage);
    return unsubscribe;
  }, [client, handleMessage]);

  // Auto-scroll to bottom
  useEffect(() => {
    if (terminalRef.current) {
      terminalRef.current.scrollTop = terminalRef.current.scrollHeight;
    }
  }, [output]);

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!input.trim()) return;

    setOutput((prev) => prev + `$ ${input}\n`);
    client.execute(input);
    setInput("");
  };

  const handleRetry = () => {
    client.resetReconnect();
  };

  const statusColor =
    connectionState === "connected"
      ? "var(--color-success)"
      : connectionState === "connecting"
        ? "var(--color-warning)"
        : connectionState === "failed"
          ? "var(--color-error)"
          : "var(--color-text-muted)";

  const statusText =
    connectionState === "connected"
      ? "Connected"
      : connectionState === "connecting"
        ? "Connecting..."
        : connectionState === "failed"
          ? "Backend unavailable"
          : "Disconnected";

  return (
    <div
      className="flex h-full flex-col text-sm"
      style={{
        background: "var(--color-surface-0)",
        fontFamily: "var(--font-jetbrains-mono)",
      }}
    >
      {/* Status bar */}
      <div
        className="flex items-center justify-between px-3 py-1 text-xs"
        style={{
          borderBottom: "1px solid var(--color-surface-3)",
          color: "var(--color-text-muted)",
        }}
      >
        <div className="flex items-center gap-2">
          <span
            className={connectionState === "connecting" ? "animate-pulse" : ""}
            style={{
              display: "inline-block",
              width: "8px",
              height: "8px",
              borderRadius: "50%",
              background: statusColor,
            }}
          />
          <span>{statusText}</span>
        </div>
        {connectionState === "failed" && (
          <button
            onClick={handleRetry}
            className="rounded px-2 py-0.5 text-xs transition-colors"
            style={{
              background: "var(--color-surface-3)",
              color: "var(--color-text-secondary)",
              cursor: "pointer",
              border: "none",
            }}
          >
            Retry
          </button>
        )}
      </div>

      {/* Terminal output */}
      <div
        ref={terminalRef}
        className="flex-1 overflow-auto whitespace-pre-wrap p-3"
        style={{ color: "var(--color-text-secondary)" }}
      >
        {output}
        {connectionState === "failed" && (
          <div className="mt-2" style={{ color: "var(--color-warning)" }}>
            {"\n"}⚠ Backend server is not running. Start it with:{" "}
            <code
              className="rounded px-1"
              style={{ background: "var(--color-surface-2)" }}
            >
              make api
            </code>
          </div>
        )}
      </div>

      {/* Input line */}
      <form
        onSubmit={handleSubmit}
        className="flex items-center px-3 py-1"
        style={{ borderTop: "1px solid var(--color-surface-3)" }}
      >
        <span className="mr-2" style={{ color: "var(--color-success)" }}>
          $
        </span>
        <input
          type="text"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          className="flex-1 bg-transparent outline-none terminal-input"
          style={{
            color: "var(--color-text-primary)",
            fontFamily: "var(--font-jetbrains-mono)",
            fontSize: "13px",
            borderRadius: "var(--radius-sm)",
            padding: "2px 4px",
            transition: "box-shadow var(--transition-fast)",
          }}
          placeholder={
            connectionState === "connected"
              ? "Type a command..."
              : "Waiting for connection..."
          }
          disabled={connectionState !== "connected"}
        />
      </form>
    </div>
  );
}
