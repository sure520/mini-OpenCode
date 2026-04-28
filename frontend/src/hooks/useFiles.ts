"use client";

/**
 * useFileActions — Registers CopilotKit actions for file operations.
 *
 * Each handler dispatches to EditorContext so that the editor UI
 * stays in sync with backend file operations triggered by the AI agent.
 *
 * Uses v1 useCopilotAction from @copilotkit/react-core (stable API).
 */

import { useCopilotAction } from "@copilotkit/react-core";
import { readFile, writeFile, editFile } from "@/lib/api";
import { useEditor } from "@/contexts/EditorContext";

/** Language mapping from file extension to Monaco language id. */
const EXT_LANG_MAP: Record<string, string> = {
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

function detectLanguage(path: string): string {
  const ext = path.substring(path.lastIndexOf("."));
  return EXT_LANG_MAP[ext] || "plaintext";
}

/** Hook to register CopilotKit actions for file operations. */
export function useFileActions() {
  const { dispatch: editorDispatch } = useEditor();

  // ── read_file ────────────────────────────────────────────
  useCopilotAction({
    name: "read_file",
    description: "Read the content of a file and open it in the editor",
    parameters: [
      {
        name: "path",
        type: "string",
        description: "Absolute path to the file",
        required: true,
      },
    ],
    handler: async ({ path }: { path: string }) => {
      const result = await readFile(path);
      if (result.data) {
        editorDispatch({
          type: "OPEN_FILE",
          path,
          content: result.data.content,
          language: detectLanguage(path),
        });
        return result.data.content;
      }
      return result.error || "Failed to read file";
    },
  });

  // ── write_file ───────────────────────────────────────────
  useCopilotAction({
    name: "write_file",
    description: "Write content to a file",
    parameters: [
      {
        name: "path",
        type: "string",
        description: "Absolute path to the file",
        required: true,
      },
      {
        name: "content",
        type: "string",
        description: "Content to write",
        required: true,
      },
    ],
    handler: async ({ path, content }: { path: string; content: string }) => {
      const result = await writeFile(path, content);
      if (result.data?.success) {
        // Update editor content and mark as saved
        editorDispatch({ type: "UPDATE_CONTENT", path, content });
        editorDispatch({ type: "MARK_SAVED", path });
        // Trigger file tree refresh to show new/updated files
        editorDispatch({ type: "FILE_TREE_REFRESH" });
      }
      return result.data?.message || result.error || "Write failed";
    },
  });

  // ── edit_file ────────────────────────────────────────────
  useCopilotAction({
    name: "edit_file",
    description: "Edit a file by replacing a unique string",
    parameters: [
      {
        name: "path",
        type: "string",
        description: "Absolute path to the file",
        required: true,
      },
      {
        name: "old_str",
        type: "string",
        description: "String to find (must be unique)",
        required: true,
      },
      {
        name: "new_str",
        type: "string",
        description: "Replacement string",
        required: true,
      },
    ],
    handler: async ({
      path,
      old_str,
      new_str,
    }: {
      path: string;
      old_str: string;
      new_str: string;
    }) => {
      const result = await editFile(path, old_str, new_str);
      if (result.data?.success) {
        // Re-read the file to get updated content for the editor
        const fresh = await readFile(path);
        if (fresh.data) {
          editorDispatch({
            type: "OPEN_FILE",
            path,
            content: fresh.data.content,
            language: detectLanguage(path),
          });
          editorDispatch({ type: "MARK_SAVED", path });
        }
        // Trigger file tree refresh
        editorDispatch({ type: "FILE_TREE_REFRESH" });
      }
      return result.data?.message || result.error || "Edit failed";
    },
  });
}
