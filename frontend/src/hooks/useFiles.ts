"use client";

import { useCopilotAction } from "@copilotkit/react-core";
import { readFile, writeFile, editFile } from "@/lib/api";
import CodeEditor from "@/components/editor/CodeEditor";
import { useState } from "react";

/** Hook to register CopilotKit actions for file operations. */
export function useFileActions() {
  const [currentFile, setCurrentFile] = useState<string | null>(null);
  const [fileContent, setFileContent] = useState<string>("");

  // Register the read_file action
  useCopilotAction({
    name: "read_file",
    description: "Read the content of a file",
    parameters: [
      { name: "path", type: "string", description: "Absolute path to the file" },
    ],
    handler: async ({ path }) => {
      const result = await readFile(path);
      if (result.data) {
        setCurrentFile(path);
        setFileContent(result.data.content);
        return result.data.content;
      }
      return result.error || "Failed to read file";
    },
  });

  // Register the write_file action
  useCopilotAction({
    name: "write_file",
    description: "Write content to a file",
    parameters: [
      { name: "path", type: "string", description: "Absolute path to the file" },
      { name: "content", type: "string", description: "Content to write" },
    ],
    handler: async ({ path, content }) => {
      const result = await writeFile(path, content);
      if (result.data?.success) {
        setCurrentFile(path);
        setFileContent(content);
      }
      return result.data?.message || result.error || "Write failed";
    },
  });

  // Register the edit_file action
  useCopilotAction({
    name: "edit_file",
    description: "Edit a file by replacing a unique string",
    parameters: [
      { name: "path", type: "string", description: "Absolute path to the file" },
      { name: "old_str", type: "string", description: "String to find (must be unique)" },
      { name: "new_str", type: "string", description: "Replacement string" },
    ],
    handler: async ({ path, old_str, new_str }) => {
      const result = await editFile(path, old_str, new_str);
      return result.data?.message || result.error || "Edit failed";
    },
  });

  return { currentFile, fileContent };
}
