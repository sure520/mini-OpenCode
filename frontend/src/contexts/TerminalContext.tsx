"use client";

import {
  createContext,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { TerminalClient, type ConnectionState } from "@/lib/ws";

// ── Context ────────────────────────────────────────────

interface TerminalContextValue {
  client: TerminalClient;
  connectionState: ConnectionState;
}

const TerminalContext = createContext<TerminalContextValue | null>(null);

export function TerminalProvider({ children }: { children: ReactNode }) {
  // Stable singleton — useMemo with empty deps runs once and avoids ref-during-render lint errors
  const client = useMemo(() => new TerminalClient(), []);
  const [connectionState, setConnectionState] = useState<ConnectionState>("disconnected");

  useEffect(() => {
    // Connect on mount — we pass a no-op message handler here;
    // actual message handling is done by consuming components.
    client.connect(
      () => {}, // onMessage — consumers attach their own via client
      undefined,
      (state) => setConnectionState(state)
    );

    return () => {
      client.disconnect();
    };
  }, [client]);

  return (
    <TerminalContext.Provider value={{ client, connectionState }}>
      {children}
    </TerminalContext.Provider>
  );
}

export function useTerminal(): TerminalContextValue {
  const ctx = useContext(TerminalContext);
  if (!ctx) {
    throw new Error("useTerminal must be used within a TerminalProvider");
  }
  return ctx;
}
