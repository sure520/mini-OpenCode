"use client";

import { useRef, useCallback } from "react";
import Editor, { type OnMount } from "@monaco-editor/react";
import type * as monacoEditor from "monaco-editor";
import { useEditor } from "@/contexts/EditorContext";
import EditorTabs from "./EditorTabs";
import EmptyState from "@/components/common/EmptyState";
import { Code2 } from "lucide-react";

// Language detection mapping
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
  ".sh": "bash",
  ".toml": "toml",
  ".sql": "sql",
  ".xml": "xml",
  ".rs": "rust",
  ".go": "go",
  ".java": "java",
  ".c": "c",
  ".cpp": "cpp",
  ".h": "c",
  ".hpp": "cpp",
  ".rb": "ruby",
  ".php": "php",
  ".swift": "swift",
  ".kt": "kotlin",
  ".scss": "scss",
  ".less": "less",
  ".graphql": "graphql",
  ".dockerfile": "dockerfile",
  ".env": "plaintext",
  ".gitignore": "plaintext",
  ".txt": "plaintext",
};

function detectLang(path: string): string {
  const dotIdx = path.lastIndexOf(".");
  if (dotIdx === -1) return "plaintext";
  const ext = path.substring(dotIdx).toLowerCase();
  return EXT_LANG_MAP[ext] || "plaintext";
}

/** Multi-file tabbed code editor using Monaco Editor. */
export default function CodeEditor() {
  const { state, dispatch } = useEditor();
  const editorRef = useRef<monacoEditor.editor.IStandaloneCodeEditor | null>(null);

  // Monaco editor mount callback
  const handleEditorMount: OnMount = useCallback((editor) => {
    editorRef.current = editor;
  }, []);

  // Content change callback
  const handleChange = useCallback(
    (value: string | undefined) => {
      if (value !== undefined && state.activeFile) {
        dispatch({ type: "UPDATE_CONTENT", path: state.activeFile, content: value });
      }
    },
    [state.activeFile, dispatch]
  );

  // No open files — show empty state
  if (!state.activeFile || state.openFiles.length === 0) {
    return (
      <div
        className="h-full flex flex-col items-center justify-center"
        style={{ background: "var(--color-surface-0)" }}
      >
        <EmptyState
          icon={<Code2 size={32} />}
          title="No file open"
          description="Open a file from the sidebar or let the AI agent read files for you"
        />
      </div>
    );
  }

  // Active file content and language
  const activeContent = state.fileContents.get(state.activeFile) ?? "";
  const activeLanguage = detectLang(state.activeFile);

  return (
    <div className="h-full flex flex-col" style={{ background: "var(--color-surface-0)" }}>
      {/* Tabs bar */}
      <EditorTabs />

      {/* Monaco Editor */}
      <div className="flex-1 overflow-hidden">
        <Editor
          height="100%"
          language={activeLanguage}
          value={activeContent}
          onChange={handleChange}
          onMount={handleEditorMount}
          path={state.activeFile}
          theme="vs-dark"
          options={{
            fontSize: 14,
            fontFamily: "var(--font-jetbrains-mono), 'JetBrains Mono', monospace",
            minimap: { enabled: true, scale: 1 },
            scrollBeyondLastLine: false,
            renderLineHighlight: "all",
            cursorBlinking: "smooth",
            smoothScrolling: true,
            padding: { top: 8 },
            lineNumbers: "on",
            bracketPairColorization: { enabled: true },
            automaticLayout: true,
          }}
        />
      </div>
    </div>
  );
}
