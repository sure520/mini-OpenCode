"use client";

/**
 * useTerminalActions — Registers CopilotKit action for terminal execution.
 *
 * Connects to the TerminalClient singleton exposed by TerminalContext
 * so the AI agent can execute shell commands via WebSocket.
 *
 * Note: TerminalClient is a singleton whose onMessage callback is set
 * once by TerminalProvider. We cannot attach a second listener to
 * capture output inline. Instead we dispatch the command via
 * client.execute() and let the TerminalView component render the
 * streaming output. The handler returns a confirmation message.
 *
 * Uses v1 useCopilotAction from @copilotkit/react-core (stable API).
 */

import { useCopilotAction } from "@copilotkit/react-core";
import { useTerminal } from "@/contexts/TerminalContext";

/** Hook to register CopilotKit terminal action with real WebSocket execution. */
export function useTerminalActions() {
  const { client, connectionState } = useTerminal();

  useCopilotAction({
    name: "execute_command",
    description:
      "Execute a shell command in the terminal. " +
      "The output will appear in the Terminal panel.",
    parameters: [
      {
        name: "command",
        type: "string",
        description: "The shell command to execute",
        required: true,
      },
    ],
    handler: async ({ command }: { command: string }) => {
      if (connectionState !== "connected") {
        return `Terminal not connected (state: ${connectionState}). Please wait for the connection to establish.`;
      }

      client.execute(command);
      return `Command "${command}" sent to terminal. Check the Terminal panel for output.`;
    },
  });
}
