/** WebSocket client for terminal I/O.
 *
 * Provides a typed WebSocket interface for executing commands
 * on the backend and receiving streaming output.
 * Uses exponential backoff with a max retry limit to avoid
 * flooding the console when the backend is unavailable.
 */

const WS_URL = process.env.NEXT_PUBLIC_WS_URL || "ws://localhost:8000";

const MAX_RECONNECT_ATTEMPTS = 5;
const INITIAL_RECONNECT_DELAY = 1000; // 1s
const MAX_RECONNECT_DELAY = 30000; // 30s

export interface TerminalOutput {
  type: "output";
  stdout: string;
  stderr: string;
  returncode: number;
}

export interface TerminalError {
  type: "error";
  message: string;
}

export type TerminalMessage = TerminalOutput | TerminalError | { type: "pong" };

export type ConnectionState = "disconnected" | "connecting" | "connected" | "failed";

export class TerminalClient {
  private ws: WebSocket | null = null;
  private onMessage: ((msg: TerminalMessage) => void) | null = null;
  private onError: ((err: Event) => void) | null = null;
  private onStateChange: ((state: ConnectionState) => void) | null = null;
  private reconnectTimer: ReturnType<typeof setTimeout> | null = null;
  private reconnectAttempts = 0;
  private intentionalClose = false;
  private _state: ConnectionState = "disconnected";
  private messageListeners = new Set<(msg: TerminalMessage) => void>();

  /** Current connection state. */
  get state(): ConnectionState {
    return this._state;
  }

  private setState(state: ConnectionState) {
    this._state = state;
    this.onStateChange?.(state);
  }

  /** Connect to the terminal WebSocket server. */
  connect(
    onMessage: (msg: TerminalMessage) => void,
    onError?: (err: Event) => void,
    onStateChange?: (state: ConnectionState) => void
  ) {
    this.onMessage = onMessage;
    this.onError = onError || null;
    this.onStateChange = onStateChange || null;
    this.intentionalClose = false;
    this.reconnectAttempts = 0;

    this.createConnection();
  }

  private createConnection() {
    if (this.intentionalClose) return;

    this.setState("connecting");
    this.ws = new WebSocket(`${WS_URL}/ws/terminal`);

    this.ws.onopen = () => {
      console.log("[Terminal] Connected");
      this.reconnectAttempts = 0;
      this.setState("connected");
    };

    this.ws.onmessage = (event) => {
      try {
        const data = JSON.parse(event.data) as TerminalMessage;
        this.onMessage?.(data);
        this.messageListeners.forEach((listener) => listener(data));
      } catch {
        console.error("[Terminal] Failed to parse message:", event.data);
      }
    };

    this.ws.onerror = () => {
      // Don't log every error — onclose will handle reconnect logic.
      // The browser logs its own WS errors; we only need to notify
      // the consumer once via the "failed" state.
      this.onError?.(new Event("error"));
    };

    this.ws.onclose = () => {
      this.setState("disconnected");

      if (this.intentionalClose) return;

      if (this.reconnectAttempts >= MAX_RECONNECT_ATTEMPTS) {
        console.warn(
          `[Terminal] Max reconnect attempts (${MAX_RECONNECT_ATTEMPTS}) reached. Giving up.`
        );
        this.setState("failed");
        return;
      }

      const delay = Math.min(
        INITIAL_RECONNECT_DELAY * 2 ** this.reconnectAttempts,
        MAX_RECONNECT_DELAY
      );
      this.reconnectAttempts++;
      console.log(
        `[Terminal] Disconnected, reconnecting in ${delay / 1000}s (attempt ${this.reconnectAttempts}/${MAX_RECONNECT_ATTEMPTS})...`
      );

      this.reconnectTimer = setTimeout(() => {
        this.createConnection();
      }, delay);
    };
  }

  /** Execute a command on the backend. */
  execute(command: string, timeout = 60) {
    this.send({ type: "execute", command, timeout });
  }

  /** Kill the currently running process. */
  kill() {
    this.send({ type: "kill" });
  }

  /** Send a ping to keep the connection alive. */
  ping() {
    this.send({ type: "ping" });
  }

  /** Disconnect from the WebSocket server. */
  disconnect() {
    this.intentionalClose = true;
    if (this.reconnectTimer) {
      clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }
    this.onMessage = null;
    this.onError = null;
    this.onStateChange = null;
    if (this.ws) {
      this.ws.close();
      this.ws = null;
    }
    this.setState("disconnected");
  }

  /** Subscribe to incoming messages. Returns an unsubscribe function. */
  subscribe(listener: (msg: TerminalMessage) => void): () => void {
    this.messageListeners.add(listener);
    return () => {
      this.messageListeners.delete(listener);
    };
  }

  /** Reset reconnect attempts so the client will try again. */
  resetReconnect() {
    this.reconnectAttempts = 0;
    this.intentionalClose = false;
    if (this._state === "failed") {
      this.createConnection();
    }
  }

  private send(data: Record<string, unknown>) {
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify(data));
    } else {
      console.warn("[Terminal] WebSocket not connected, dropping message");
    }
  }
}
