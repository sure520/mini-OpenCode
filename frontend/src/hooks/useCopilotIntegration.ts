"use client";

/**
 * useCopilotIntegration — Centralised CopilotKit integration hook.
 *
 * Registers readable context and frontend actions so the AI agent
 * can read workspace state and trigger UI side-effects.
 *
 * API choice:
 *   - useCopilotReadable / useCopilotAction  (v1, from @copilotkit/react-core)
 *     These are stable and well-tested. v2 equivalents (useAgentContext,
 *     useFrontendTool) have a slightly different signature; we use v1
 *     for maximum compatibility since both coexist in v1.55.1.
 */

import { useCopilotReadable, useCopilotAction } from "@copilotkit/react-core";
import { useEditor } from "@/contexts/EditorContext";
import { useChat } from "@/contexts/ChatContext";
import { usePanel } from "@/contexts/PanelContext";
import { readFile } from "@/lib/api";

export function useCopilotIntegration() {
  const { state: editorState, dispatch: editorDispatch } = useEditor();
  const { state: chatState } = useChat();
  const { dispatch: panelDispatch } = usePanel();

  // ── 1. Share workspace state with AI ─────────────────────
  useCopilotReadable({
    description:
      "Current workspace state including the active file path, list of open files, agent status, and selected agent type.",
    value: {
      activeFile: editorState.activeFile,
      openFiles: editorState.openFiles.map((f) => f.path),
      agentStatus: chatState.agentStatus,
      activeAgent: chatState.activeAgent,
    },
  });

  // ── 2. open_file_in_editor action ────────────────────────
  useCopilotAction({
    name: "open_file_in_editor",
    description:
      "Open a file in the code editor. Use this when the user wants to view or edit a specific file.",
    parameters: [
      {
        name: "path",
        type: "string",
        description: "Absolute path to the file to open",
        required: true,
      },
    ],
    handler: async ({ path }: { path: string }) => {
      const result = await readFile(path);
      if (result.data) {
        const ext = path.substring(path.lastIndexOf("."));
        const langMap: Record<string, string> = {
          ".py": "python",
          ".ts": "typescript",
          ".tsx": "typescript",
          ".js": "javascript",
          ".jsx": "javascript",
          ".json": "json",
          ".yaml": "yaml",
          ".yml": "yaml",
          ".md": "markdown",
          ".css": "css",
          ".html": "html",
          ".sh": "shell",
          ".bash": "shell",
        };
        editorDispatch({
          type: "OPEN_FILE",
          path,
          content: result.data.content,
          language: langMap[ext] || "plaintext",
        });
        return `Opened ${path} in editor`;
      }
      return `Failed to open file: ${result.error}`;
    },
  });

  // ── 3. switch_bottom_panel action ────────────────────────
  useCopilotAction({
    name: "switch_bottom_panel",
    description:
      "Switch the bottom panel tab to terminal, todo, or workflow view.",
    parameters: [
      {
        name: "tab",
        type: "string",
        description: "Tab name: 'terminal', 'todo', or 'workflow'",
        required: true,
      },
    ],
    handler: async ({ tab }: { tab: string }) => {
      const validTabs = ["terminal", "todo", "workflow"] as const;
      type TabType = (typeof validTabs)[number];
      if (validTabs.includes(tab as TabType)) {
        panelDispatch({ type: "SET_BOTTOM_TAB", tab: tab as TabType });
        return `Switched to ${tab} panel`;
      }
      return `Invalid tab: ${tab}. Must be one of: terminal, todo, workflow`;
    },
  });
}
