"use client";

import { useRef, useState } from "react";
import Editor from "@monaco-editor/react";

/** Code editor component using Monaco Editor. */
export default function CodeEditor() {
  const [filePath, setFilePath] = useState<string | null>(null);
  const [content, setContent] = useState<string>(
    '// Welcome to mini-OpenCode\n// Open a file from the sidebar or let the AI agent read files for you\n'
  );
  const [language, setLanguage] = useState<string>("python");

  return (
    <div className="flex h-full flex-col">
      {/* Tab bar */}
      <div className="flex items-center border-b border-gray-800 bg-gray-900">
        {filePath ? (
          <div className="flex items-center gap-2 px-3 py-1">
            <span className="text-xs text-gray-300">{filePath}</span>
            <button
              onClick={() => setFilePath(null)}
              className="text-gray-500 hover:text-gray-300"
            >
              x
            </button>
          </div>
        ) : (
          <div className="px-3 py-1 text-xs text-gray-500">
            No file open
          </div>
        )}
      </div>
      {/* Monaco Editor */}
      <div className="flex-1">
        <Editor
          height="100%"
          language={language}
          value={content}
          theme="vs-dark"
          onChange={(value) => setContent(value || "")}
          options={{
            fontSize: 13,
            fontFamily: "var(--font-geist-mono), monospace",
            minimap: { enabled: false },
            scrollBeyondLastLine: false,
            wordWrap: "on",
            lineNumbers: "on",
            renderLineHighlight: "gutter",
            automaticLayout: true,
          }}
        />
      </div>
    </div>
  );
}
