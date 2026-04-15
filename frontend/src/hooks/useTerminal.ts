"use client";

import { useCopilotAction } from "@copilotkit/react-core";

/** Hook to register CopilotKit actions for terminal operations. */
export function useTerminalActions() {
  useCopilotAction({
    name: "execute_command",
    description: "Execute a shell command and return the output",
    parameters: [
      { name: "command", type: "string", description: "The shell command to execute" },
    ],
    handler: async ({ command }) => {
      // This will be handled by the backend agent via the AG-UI protocol
      return `Command: ${command} (executed via agent)`;
    },
  });
}
