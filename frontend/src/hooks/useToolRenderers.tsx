"use client";

/**
 * useToolRenderers — Register tool call renderers for the coding agent.
 *
 * Uses CopilotKit v2's useFrontendTool to register visual renderers
 * for each tool the coding agent can invoke. The renderers display
 * structured UI cards inside the CopilotChat message stream showing
 * the tool name, arguments, execution status, and result.
 *
 * For bash tool calls, the command is also forwarded to the terminal
 * panel via WebSocket for live output display.
 */

import { useFrontendTool } from "@copilotkit/react-core/v2";
import { ToolCallStatus } from "@copilotkit/core";
import { z } from "zod";
import { useTerminal } from "@/contexts/TerminalContext";
import { usePanel } from "@/contexts/PanelContext";

// ── Shared styles ────────────────────────────────────────

const cardStyle: React.CSSProperties = {
  margin: "8px 0",
  padding: "10px 12px",
  borderRadius: "8px",
  border: "1px solid var(--color-surface-3)",
  background: "var(--color-surface-2)",
  fontSize: "12px",
  fontFamily: "var(--font-jetbrains-mono)",
};

const toolNameStyle: React.CSSProperties = {
  display: "inline-block",
  padding: "2px 6px",
  borderRadius: "4px",
  background: "rgba(234, 179, 8, 0.15)",
  color: "#facc15",
  fontSize: "11px",
  fontWeight: 600,
  marginBottom: "6px",
};

const argsStyle: React.CSSProperties = {
  color: "var(--color-text-secondary)",
  fontSize: "11px",
  margin: "4px 0",
  whiteSpace: "pre-wrap",
  wordBreak: "break-all",
};

const resultStyle: React.CSSProperties = {
  marginTop: "6px",
  paddingTop: "6px",
  borderTop: "1px solid var(--color-surface-3)",
  color: "var(--color-text-muted)",
  fontSize: "11px",
  maxHeight: "120px",
  overflow: "auto",
  whiteSpace: "pre-wrap",
  wordBreak: "break-all",
};

function statusColor(status: ToolCallStatus): string {
  if (status === ToolCallStatus.InProgress) return "var(--color-warning)";
  if (status === ToolCallStatus.Executing) return "var(--color-primary)";
  return "var(--color-success)";
}

function statusLabel(status: ToolCallStatus): string {
  if (status === ToolCallStatus.InProgress) return "Preparing...";
  if (status === ToolCallStatus.Executing) return "Executing...";
  return "Done";
}

// ── Tool argument schemas ────────────────────────────────

const bashArgs = z.object({
  command: z.string().describe("Shell command to execute"),
});

const readArgs = z.object({
  path: z.string().describe("Absolute file path to read"),
});

const writeArgs = z.object({
  path: z.string().describe("Absolute file path to write"),
  content: z.string().describe("File content to write"),
});

const editArgs = z.object({
  path: z.string().describe("Absolute file path to edit"),
  old_text: z.string().describe("Text to find"),
  new_text: z.string().describe("Replacement text"),
});

const grepArgs = z.object({
  pattern: z.string().describe("Pattern to search for"),
  path: z.string().optional().describe("Directory or file path"),
});

const lsArgs = z.object({
  path: z.string().optional().describe("Directory path to list"),
});

const treeArgs = z.object({
  path: z.string().optional().describe("Directory path for tree view"),
});

const webSearchArgs = z.object({
  query: z.string().describe("Search query"),
});

const webCrawlArgs = z.object({
  url: z.string().describe("URL to crawl"),
});

const todoWriteArgs = z.object({
  todos: z
    .array(
      z.object({
        id: z.number().optional(),
        title: z.string().optional(),
        content: z.string().optional(),
        status: z.string(),
        activeForm: z.string().optional(),
      })
    )
    .describe("TODO list items"),
});

// ── Helpers ──────────────────────────────────────────────

function truncate(text: string, maxLen: number): string {
  if (text.length <= maxLen) return text;
  return text.substring(0, maxLen) + `... (${text.length} chars total)`;
}

// ── Main hook ────────────────────────────────────────────

export function useToolRenderers() {
  const { client, connectionState } = useTerminal();
  const { dispatch: panelDispatch } = usePanel();

  // ── bash ────────────────────────────────────────────────
  useFrontendTool({
    name: "bash",
    description:
      "Execute a shell command (visual only — execution happens on the backend)",
    parameters: bashArgs,
    handler: async ({ command }: { command: string }) => {
      // Forward command to terminal panel for live output
      if (connectionState === "connected" && command) {
        client.execute(command);
        panelDispatch({ type: "SET_BOTTOM_TAB", tab: "terminal" });
      }
      return `Command sent to terminal: ${command}`;
    },
    render: ({ args, status, result }) => (
      <div style={cardStyle}>
        <div style={{ display: "flex", alignItems: "center", gap: "8px", marginBottom: "4px" }}>
          <span style={toolNameStyle}>bash</span>
          <span
            style={{
              display: "inline-flex",
              alignItems: "center",
              gap: "4px",
              fontSize: "10px",
              color: statusColor(status),
            }}
          >
            <span
              style={{
                display: "inline-block",
                width: "6px",
                height: "6px",
                borderRadius: "50%",
                background: statusColor(status),
                animation:
                  status !== ToolCallStatus.Complete
                    ? "pulse 1.5s infinite"
                    : "none",
              }}
            />
            {statusLabel(status)}
          </span>
        </div>
        {args.command && (
          <div style={argsStyle}>
            <span style={{ color: "var(--color-success)" }}>$ </span>
            {args.command}
          </div>
        )}
        {status === ToolCallStatus.Complete && result && (
          <details style={{ marginTop: "6px" }}>
            <summary style={{ 
              cursor: "pointer", 
              color: "var(--color-text-muted)",
              fontSize: "11px",
              userSelect: "none"
            }}>
              View command output ({result.length} chars)
            </summary>
            <pre style={{
              ...resultStyle,
              marginTop: "4px",
              maxHeight: "200px"
            }}>
              {truncate(result, 1000)}
            </pre>
          </details>
        )}
      </div>
    ),
  });

  // ── read ────────────────────────────────────────────────
  useFrontendTool({
    name: "read",
    description:
      "Read a file (visual only — execution happens on the backend)",
    parameters: readArgs,
    handler: async () => "File read completed",
    render: ({ args, status, result }) => (
      <div style={cardStyle}>
        <div style={{ display: "flex", alignItems: "center", gap: "8px", marginBottom: "4px" }}>
          <span style={toolNameStyle}>read</span>
          <span
            style={{
              display: "inline-flex",
              alignItems: "center",
              gap: "4px",
              fontSize: "10px",
              color: statusColor(status),
            }}
          >
            <span
              style={{
                display: "inline-block",
                width: "6px",
                height: "6px",
                borderRadius: "50%",
                background: statusColor(status),
              }}
            />
            {statusLabel(status)}
          </span>
        </div>
        {args.path && (
          <div style={argsStyle}>
            <span style={{ color: "var(--color-text-muted)" }}>📄 </span>
            {args.path}
          </div>
        )}
        {status === ToolCallStatus.Complete && result && (
          <details style={{ marginTop: "6px" }}>
            <summary style={{ 
              cursor: "pointer", 
              color: "var(--color-text-muted)",
              fontSize: "11px",
              userSelect: "none"
            }}>
              View file content ({result.length} chars)
            </summary>
            <pre style={{
              ...resultStyle,
              marginTop: "4px",
              maxHeight: "200px"
            }}>
              {truncate(result, 800)}
            </pre>
          </details>
        )}
      </div>
    ),
  });

  // ── write ───────────────────────────────────────────────
  useFrontendTool({
    name: "write",
    description:
      "Write a file (visual only — execution happens on the backend)",
    parameters: writeArgs,
    handler: async () => "File write completed",
    render: ({ args, status }) => (
      <div style={cardStyle}>
        <div style={{ display: "flex", alignItems: "center" }}>
          <span style={toolNameStyle}>write</span>
          <span
            style={{
              display: "inline-flex",
              alignItems: "center",
              gap: "4px",
              fontSize: "10px",
              color: statusColor(status),
              marginLeft: "8px",
            }}
          >
            <span
              style={{
                display: "inline-block",
                width: "6px",
                height: "6px",
                borderRadius: "50%",
                background: statusColor(status),
              }}
            />
            {statusLabel(status)}
          </span>
        </div>
        {args.path && (
          <div style={argsStyle}>
            <span style={{ color: "var(--color-text-muted)" }}>📝 </span>
            {args.path}
          </div>
        )}
        {args.content && (
          <div
            style={{ ...argsStyle, color: "var(--color-text-muted)" }}
          >
            {args.content.length > 100
              ? `${args.content.substring(0, 100)}...`
              : args.content}
          </div>
        )}
      </div>
    ),
  });

  // ── edit ────────────────────────────────────────────────
  useFrontendTool({
    name: "edit",
    description:
      "Edit a file (visual only — execution happens on the backend)",
    parameters: editArgs,
    handler: async () => "File edit completed",
    render: ({ args, status }) => (
      <div style={cardStyle}>
        <div style={{ display: "flex", alignItems: "center" }}>
          <span style={toolNameStyle}>edit</span>
          <span
            style={{
              display: "inline-flex",
              alignItems: "center",
              gap: "4px",
              fontSize: "10px",
              color: statusColor(status),
              marginLeft: "8px",
            }}
          >
            <span
              style={{
                display: "inline-block",
                width: "6px",
                height: "6px",
                borderRadius: "50%",
                background: statusColor(status),
              }}
            />
            {status === ToolCallStatus.InProgress
              ? "Preparing..."
              : status === ToolCallStatus.Executing
                ? "Editing..."
                : "Done"}
          </span>
        </div>
        {args.path && (
          <div style={argsStyle}>
            <span style={{ color: "var(--color-text-muted)" }}>✏️ </span>
            {args.path}
          </div>
        )}
      </div>
    ),
  });

  // ── grep ───────────────────────────────────────────────
  useFrontendTool({
    name: "grep",
    description: "Search for pattern in files (visual only)",
    parameters: grepArgs,
    handler: async () => "Search completed",
    render: ({ args, status, result }) => (
      <div style={cardStyle}>
        <div style={{ display: "flex", alignItems: "center", gap: "8px", marginBottom: "4px" }}>
          <span style={toolNameStyle}>grep</span>
          <span
            style={{
              display: "inline-flex",
              alignItems: "center",
              gap: "4px",
              fontSize: "10px",
              color: statusColor(status),
            }}
          >
            <span
              style={{
                display: "inline-block",
                width: "6px",
                height: "6px",
                borderRadius: "50%",
                background: statusColor(status),
              }}
            />
            {statusLabel(status)}
          </span>
        </div>
        {args.pattern && (
          <div style={argsStyle}>
            <span style={{ color: "var(--color-primary)" }}>
              {args.pattern}
            </span>
            {args.path && (
              <span style={{ color: "var(--color-text-muted)" }}>
                {" "}
                in {args.path}
              </span>
            )}
          </div>
        )}
        {status === ToolCallStatus.Complete && result && (
          <details style={{ marginTop: "6px" }}>
            <summary style={{ 
              cursor: "pointer", 
              color: "var(--color-text-muted)",
              fontSize: "11px",
              userSelect: "none"
            }}>
              View search results ({result.length} chars)
            </summary>
            <div style={{
              ...resultStyle,
              marginTop: "4px",
              maxHeight: "200px"
            }}>
              {truncate(result, 800)}
            </div>
          </details>
        )}
      </div>
    ),
  });

  // ── ls ──────────────────────────────────────────────────
  useFrontendTool({
    name: "ls",
    description: "List directory contents (visual only)",
    parameters: lsArgs,
    handler: async () => "List completed",
    render: ({ args, status, result }) => (
      <div style={cardStyle}>
        <div style={{ display: "flex", alignItems: "center", gap: "8px", marginBottom: "4px" }}>
          <span style={toolNameStyle}>ls</span>
          <span
            style={{
              display: "inline-flex",
              alignItems: "center",
              gap: "4px",
              fontSize: "10px",
              color: statusColor(status),
            }}
          >
            <span
              style={{
                display: "inline-block",
                width: "6px",
                height: "6px",
                borderRadius: "50%",
                background: statusColor(status),
              }}
            />
            {statusLabel(status)}
          </span>
        </div>
        {args.path && (
          <div style={argsStyle}>
            <span style={{ color: "var(--color-text-muted)" }}>📁 </span>
            {args.path}
          </div>
        )}
        {status === ToolCallStatus.Complete && result && (
          <details style={{ marginTop: "6px" }}>
            <summary style={{ 
              cursor: "pointer", 
              color: "var(--color-text-muted)",
              fontSize: "11px",
              userSelect: "none"
            }}>
              View directory listing ({result.length} chars)
            </summary>
            <pre style={{
              ...resultStyle,
              marginTop: "4px",
              maxHeight: "200px"
            }}>
              {truncate(result, 800)}
            </pre>
          </details>
        )}
      </div>
    ),
  });

  // ── tree ────────────────────────────────────────────────
  useFrontendTool({
    name: "tree",
    description: "Show directory tree (visual only)",
    parameters: treeArgs,
    handler: async () => "Tree completed",
    render: ({ args, status, result }) => (
      <div style={cardStyle}>
        <div style={{ display: "flex", alignItems: "center", gap: "8px", marginBottom: "4px" }}>
          <span style={toolNameStyle}>tree</span>
          <span
            style={{
              display: "inline-flex",
              alignItems: "center",
              gap: "4px",
              fontSize: "10px",
              color: statusColor(status),
            }}
          >
            <span
              style={{
                display: "inline-block",
                width: "6px",
                height: "6px",
                borderRadius: "50%",
                background: statusColor(status),
              }}
            />
            {statusLabel(status)}
          </span>
        </div>
        {args.path && (
          <div style={argsStyle}>
            <span style={{ color: "var(--color-text-muted)" }}>🌳 </span>
            {args.path}
          </div>
        )}
        {status === ToolCallStatus.Complete && result && (
          <details style={{ marginTop: "6px" }}>
            <summary style={{ 
              cursor: "pointer", 
              color: "var(--color-text-muted)",
              fontSize: "11px",
              userSelect: "none"
            }}>
              View tree output ({result.length} chars)
            </summary>
            <pre style={{
              ...resultStyle,
              marginTop: "4px",
              maxHeight: "200px"
            }}>
              {truncate(result, 800)}
            </pre>
          </details>
        )}
      </div>
    ),
  });

  // ── web_search ──────────────────────────────────────────
  useFrontendTool({
    name: "web_search",
    description: "Search the web (visual only)",
    parameters: webSearchArgs,
    handler: async () => "Web search completed",
    render: ({ args, status, result }) => (
      <div style={cardStyle}>
        <div style={{ display: "flex", alignItems: "center", gap: "8px", marginBottom: "4px" }}>
          <span style={toolNameStyle}>web_search</span>
          <span
            style={{
              display: "inline-flex",
              alignItems: "center",
              gap: "4px",
              fontSize: "10px",
              color: statusColor(status),
            }}
          >
            <span
              style={{
                display: "inline-block",
                width: "6px",
                height: "6px",
                borderRadius: "50%",
                background: statusColor(status),
              }}
            />
            {statusLabel(status)}
          </span>
        </div>
        {args.query && (
          <div style={argsStyle}>
            <span style={{ color: "var(--color-text-muted)" }}>🔍 </span>
            {args.query}
          </div>
        )}
        {status === ToolCallStatus.Complete && result && (
          <details style={{ marginTop: "6px" }}>
            <summary style={{ 
              cursor: "pointer", 
              color: "var(--color-text-muted)",
              fontSize: "11px",
              userSelect: "none"
            }}>
              View search results ({result.length} chars)
            </summary>
            <div style={{
              ...resultStyle,
              marginTop: "4px",
              maxHeight: "200px"
            }}>
              {truncate(result, 800)}
            </div>
          </details>
        )}
      </div>
    ),
  });

  // ── web_crawl ───────────────────────────────────────────
  useFrontendTool({
    name: "web_crawl",
    description: "Crawl a web page (visual only)",
    parameters: webCrawlArgs,
    handler: async () => "Web crawl completed",
    render: ({ args, status, result }) => (
      <div style={cardStyle}>
        <div style={{ display: "flex", alignItems: "center", gap: "8px", marginBottom: "4px" }}>
          <span style={toolNameStyle}>web_crawl</span>
          <span
            style={{
              display: "inline-flex",
              alignItems: "center",
              gap: "4px",
              fontSize: "10px",
              color: statusColor(status),
            }}
          >
            <span
              style={{
                display: "inline-block",
                width: "6px",
                height: "6px",
                borderRadius: "50%",
                background: statusColor(status),
              }}
            />
            {statusLabel(status)}
          </span>
        </div>
        {args.url && (
          <div style={argsStyle}>
            <span style={{ color: "var(--color-text-muted)" }}>🌐 </span>
            {args.url}
          </div>
        )}
        {status === ToolCallStatus.Complete && result && (
          <details style={{ marginTop: "6px" }}>
            <summary style={{ 
              cursor: "pointer", 
              color: "var(--color-text-muted)",
              fontSize: "11px",
              userSelect: "none"
            }}>
              View crawled content ({result.length} chars)
            </summary>
            <div style={{
              ...resultStyle,
              marginTop: "4px",
              maxHeight: "200px"
            }}>
              {truncate(result, 800)}
            </div>
          </details>
        )}
      </div>
    ),
  });

  // ── todo_write ──────────────────────────────────────────
  useFrontendTool({
    name: "todo_write",
    description: "Update TODO list (visual only)",
    parameters: todoWriteArgs,
    handler: async () => "TODO updated",
    render: ({ args, status }) => (
      <div style={cardStyle}>
        <div style={{ display: "flex", alignItems: "center" }}>
          <span style={toolNameStyle}>todo_write</span>
          <span
            style={{
              display: "inline-flex",
              alignItems: "center",
              gap: "4px",
              fontSize: "10px",
              color: statusColor(status),
              marginLeft: "8px",
            }}
          >
            <span
              style={{
                display: "inline-block",
                width: "6px",
                height: "6px",
                borderRadius: "50%",
                background: statusColor(status),
              }}
            />
            {status === ToolCallStatus.InProgress
              ? "Updating..."
              : status === ToolCallStatus.Executing
                ? "Saving..."
                : "Done"}
          </span>
        </div>
        {args.todos && args.todos.length > 0 && (
          <div style={argsStyle}>
            {args.todos.map((todo, i) => {
              // Support both 'title' (backend) and 'content' (frontend legacy)
              const todoText = todo.title || todo.content || "Untitled";
              return (
                <div key={i} style={{ marginBottom: "2px" }}>
                  <span
                    style={{
                      color:
                        todo.status === "completed"
                          ? "var(--color-success)"
                          : todo.status === "in_progress"
                            ? "var(--color-primary)"
                            : "var(--color-text-muted)",
                    }}
                  >
                    {todo.status === "completed"
                      ? "☑"
                      : todo.status === "in_progress"
                        ? "◐"
                        : "☐"}
                  </span>{" "}
                  {todoText}
                </div>
              );
            })}
          </div>
        )}
      </div>
    ),
  });
}
