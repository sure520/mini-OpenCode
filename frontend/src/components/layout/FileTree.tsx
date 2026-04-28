"use client";

import { useState, useEffect, useCallback } from "react";
import {
  File,
  Folder,
  FolderOpen,
  ChevronRight,
  ChevronDown,
  AlertCircle,
} from "lucide-react";
import { useEditor } from "@/contexts/EditorContext";
import { listDirectory, readFile, getProjectRoot } from "@/lib/api";
import LoadingSpinner from "@/components/common/LoadingSpinner";

// ── Types ────────────────────────────────────────────

interface TreeNode {
  name: string;
  path: string;
  type: "file" | "directory";
  children?: TreeNode[];
  loaded?: boolean;
}

// Max children to display per directory
const MAX_CHILDREN = 200;

// Known directory patterns to skip
const HIDDEN_DIRS = new Set([
  "node_modules",
  ".git",
  "__pycache__",
  ".next",
  ".venv",
  ".mypy_cache",
  ".pytest_cache",
  ".ruff_cache",
]);

// ── Language extension to detect file type for icon color ──

const CODE_EXTS = new Set([
  ".py", ".ts", ".tsx", ".js", ".jsx", ".rs", ".go", ".java",
  ".c", ".cpp", ".h", ".rb", ".php", ".swift", ".kt",
]);
const CONFIG_EXTS = new Set([
  ".json", ".yaml", ".yml", ".toml", ".xml", ".env", ".ini", ".cfg",
]);

function getFileColor(name: string): string {
  const dotIdx = name.lastIndexOf(".");
  if (dotIdx === -1) return "var(--color-text-muted)";
  const ext = name.substring(dotIdx).toLowerCase();
  if (CODE_EXTS.has(ext)) return "var(--color-accent)";
  if (CONFIG_EXTS.has(ext)) return "var(--color-warning)";
  if (ext === ".md") return "var(--color-info)";
  return "var(--color-text-muted)";
}

// ── Helpers ──────────────────────────────────────────

/** Parse listDirectory items into TreeNode[] */
function parseItems(items: string[], parentPath: string): TreeNode[] {
  const nodes: TreeNode[] = [];

  for (const item of items) {
    const isDir = item.endsWith("/");
    const name = isDir ? item.slice(0, -1) : item;

    // Skip hidden directories
    if (isDir && HIDDEN_DIRS.has(name)) continue;
    // Skip hidden files starting with .
    // (keep dotfiles like .env, .gitignore)

    // Build full path - handle both absolute and relative paths
    const fullPath = parentPath === "." || parentPath === "" 
      ? name 
      : `${parentPath}/${name}`;
    
    nodes.push({
      name,
      path: fullPath,
      type: isDir ? "directory" : "file",
      children: isDir ? undefined : undefined,
      loaded: isDir ? false : true,
    });
  }

  // Sort: directories first, then alphabetical
  nodes.sort((a, b) => {
    if (a.type !== b.type) return a.type === "directory" ? -1 : 1;
    return a.name.localeCompare(b.name, undefined, { sensitivity: "base" });
  });

  // Truncate if too many
  if (nodes.length > MAX_CHILDREN) {
    return nodes.slice(0, MAX_CHILDREN);
  }

  return nodes;
}

/** Detect language from file extension */
function detectLanguage(path: string): string {
  const dotIdx = path.lastIndexOf(".");
  if (dotIdx === -1) return "plaintext";
  const ext = path.substring(dotIdx).toLowerCase();
  const map: Record<string, string> = {
    ".py": "python", ".ts": "typescript", ".tsx": "typescript",
    ".js": "javascript", ".jsx": "javascript", ".json": "json",
    ".yaml": "yaml", ".yml": "yaml", ".md": "markdown",
    ".css": "css", ".html": "html", ".sh": "bash",
    ".toml": "toml", ".sql": "sql", ".xml": "xml",
  };
  return map[ext] || "plaintext";
}

// ── TreeItem Component ──────────────────────────────

interface TreeItemProps {
  node: TreeNode;
  depth: number;
  expanded: Set<string>;
  loading: Set<string>;
  onToggle: (node: TreeNode) => void;
  onFileClick: (node: TreeNode) => void;
  activeFile: string | null;
}

function TreeItem({
  node,
  depth,
  expanded,
  loading,
  onToggle,
  onFileClick,
  activeFile,
}: TreeItemProps) {
  const isExpanded = expanded.has(node.path);
  const isLoading = loading.has(node.path);
  const isActive = node.type === "file" && node.path === activeFile;
  const isDir = node.type === "directory";

  return (
    <div>
      <div
        className="flex items-center gap-1 py-0.5 cursor-pointer rounded"
        style={{
          paddingLeft: `${depth * 16 + 4}px`,
          paddingRight: "4px",
          background: isActive ? "var(--color-surface-3)" : "transparent",
          color: isActive ? "var(--color-text-primary)" : "var(--color-text-secondary)",
          fontSize: "12px",
          fontFamily: "var(--font-dm-sans)",
          transition: "var(--transition-fast)",
          minHeight: "24px",
          borderLeft: isActive
            ? "2px solid var(--color-primary)"
            : "2px solid transparent",
        }}
        onClick={() => (isDir ? onToggle(node) : onFileClick(node))}
        onMouseEnter={(e) => {
          if (!isActive) {
            e.currentTarget.style.background = "var(--color-surface-2)";
            e.currentTarget.style.borderLeftColor = "var(--color-primary-dim)";
          }
        }}
        onMouseLeave={(e) => {
          if (!isActive) {
            e.currentTarget.style.background = "transparent";
            e.currentTarget.style.borderLeftColor = "transparent";
          }
        }}
      >
        {/* Expand/collapse chevron for directories */}
        {isDir ? (
          <span style={{ display: "flex", alignItems: "center", width: "14px", flexShrink: 0 }}>
            {isLoading ? (
              <LoadingSpinner size="sm" />
            ) : isExpanded ? (
              <ChevronDown size={14} style={{ color: "var(--color-text-muted)" }} />
            ) : (
              <ChevronRight size={14} style={{ color: "var(--color-text-muted)" }} />
            )}
          </span>
        ) : (
          <span style={{ width: "14px", flexShrink: 0 }} />
        )}

        {/* Icon */}
        {isDir ? (
          isExpanded ? (
            <FolderOpen size={14} style={{ color: "var(--color-primary)", flexShrink: 0 }} />
          ) : (
            <Folder size={14} style={{ color: "var(--color-primary)", flexShrink: 0 }} />
          )
        ) : (
          <File size={14} style={{ color: getFileColor(node.name), flexShrink: 0 }} />
        )}

        {/* Name */}
        <span
          className="truncate"
          style={{
            marginLeft: "4px",
            fontWeight: isDir ? 500 : 400,
          }}
        >
          {node.name}
        </span>
      </div>

      {/* Children (recursive) */}
      {isDir && isExpanded && node.children && (
        <div>
          {node.children.map((child) => (
            <TreeItem
              key={child.path}
              node={child}
              depth={depth + 1}
              expanded={expanded}
              loading={loading}
              onToggle={onToggle}
              onFileClick={onFileClick}
              activeFile={activeFile}
            />
          ))}
        </div>
      )}
    </div>
  );
}

// ── FileTree Component ──────────────────────────────

export default function FileTree() {
  const { state, dispatch } = useEditor();
  const [roots, setRoots] = useState<TreeNode[]>([]);
  const [expanded, setExpanded] = useState<Set<string>>(new Set());
  const [loading, setLoading] = useState<Set<string>>(new Set());
  const [error, setError] = useState<string | null>(null);
  const [initialLoading, setInitialLoading] = useState(true);
  const [projectRoot, setProjectRoot] = useState<string | null>(null);

  // Load project root on mount
  useEffect(() => {
    let cancelled = false;

    async function loadProjectRoot() {
      const result = await getProjectRoot();
      if (cancelled) return;

      if (result.error || !result.data) {
        setError(result.error || "Failed to load project root");
        setInitialLoading(false);
        return;
      }

      setProjectRoot(result.data.project_root);
    }

    loadProjectRoot();
    return () => { cancelled = true; };
  }, []);

  // Load root directory when project root is available OR when refresh is triggered
  useEffect(() => {
    if (!projectRoot) return;

    const currentRoot = projectRoot; // Capture for closure
    const currentExpanded = new Set(expanded); // Capture expanded state
    let cancelled = false;

    // Helper: Refresh children of expanded directories
    async function refreshExpandedNodes(
      nodes: TreeNode[],
      expandedPaths: Set<string>,
      parentPath: string
    ): Promise<TreeNode[]> {
      const refreshed: TreeNode[] = [];

      for (const node of nodes) {
        if (cancelled) return refreshed;
        if (node.type === "directory" && expandedPaths.has(node.path)) {
          // Reload children for expanded directories
          const result = await listDirectory(node.path);
          if (result.data) {
            const children = parseItems(result.data.items, node.path);
            // Recursively refresh subdirectories
            const refreshedChildren = await refreshExpandedNodes(
              children,
              expandedPaths,
              node.path
            );
            refreshed.push({
              ...node,
              children: refreshedChildren,
              loaded: true,
            });
          }
        } else {
          refreshed.push(node);
        }
      }

      return refreshed;
    }

    async function loadRoot() {
      setInitialLoading(true);
      const result = await listDirectory(currentRoot);
      
      if (cancelled) return;

      if (result.error || !result.data) {
        setError(result.error || "Failed to load file tree");
        setInitialLoading(false);
        return;
      }

      const nodes = parseItems(result.data.items, currentRoot);
      
      // Re-load children for expanded directories to reflect new files
      const refreshedNodes = await refreshExpandedNodes(nodes, currentExpanded, currentRoot);
      
      if (!cancelled) {
        setRoots(refreshedNodes);
        setError(null);
        setInitialLoading(false);
      }
    }

    loadRoot();
    return () => { cancelled = true; };
  }, [projectRoot, state.refreshCounter]); // Re-run when refreshCounter changes

  // Toggle directory expand/collapse
  const handleToggle = useCallback(
    async (node: TreeNode) => {
      const newExpanded = new Set(expanded);

      if (newExpanded.has(node.path)) {
        // Collapse
        newExpanded.delete(node.path);
        setExpanded(newExpanded);
        return;
      }

      // Expand — load children if not yet loaded
      newExpanded.add(node.path);
      setExpanded(newExpanded);

      if (!node.loaded) {
        const newLoading = new Set(loading);
        newLoading.add(node.path);
        setLoading(newLoading);

        const result = await listDirectory(node.path);

        const doneLoading = new Set(loading);
        doneLoading.delete(node.path);
        setLoading(doneLoading);

        if (result.data) {
          const children = parseItems(result.data.items, node.path);
          node.children = children;
          node.loaded = true;
          // Force re-render
          setRoots((prev) => [...prev]);
        }
      }
    },
    [expanded, loading]
  );

  // File click — open in editor
  const handleFileClick = useCallback(
    async (node: TreeNode) => {
      // Already open? Just switch to it.
      const alreadyOpen = state.openFiles.some((f) => f.path === node.path);
      if (alreadyOpen) {
        dispatch({ type: "SET_ACTIVE_FILE", path: node.path });
        return;
      }

      // Load file content from API
      const result = await readFile(node.path);
      if (result.data) {
        dispatch({
          type: "OPEN_FILE",
          path: node.path,
          content: result.data.content,
          language: detectLanguage(node.path),
        });
      }
    },
    [state.openFiles, dispatch]
  );

  // Error state
  if (error && roots.length === 0) {
    return (
      <div className="flex flex-col items-center gap-2 py-4">
        <AlertCircle size={16} style={{ color: "var(--color-error)" }} />
        <span style={{ fontSize: "11px", color: "var(--color-text-muted)", textAlign: "center" }}>
          {error}
        </span>
        <button
          style={{
            fontSize: "11px",
            color: "var(--color-primary)",
            background: "transparent",
            border: "none",
            cursor: "pointer",
            textDecoration: "underline",
          }}
          onClick={() => window.location.reload()}
        >
          Retry
        </button>
      </div>
    );
  }

  // Loading state
  if (initialLoading) {
    return (
      <div className="flex items-center justify-center py-6">
        <LoadingSpinner size="sm" />
      </div>
    );
  }

  // Empty state
  if (roots.length === 0) {
    return (
      <div className="py-4">
        <span style={{ fontSize: "11px", color: "var(--color-text-muted)" }}>
          No files found
        </span>
      </div>
    );
  }

  return (
    <div className="py-1">
      {roots.map((node) => (
        <TreeItem
          key={node.path}
          node={node}
          depth={0}
          expanded={expanded}
          loading={loading}
          onToggle={handleToggle}
          onFileClick={handleFileClick}
          activeFile={state.activeFile}
        />
      ))}
    </div>
  );
}
