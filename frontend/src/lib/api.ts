/** Backend API client for mini-OpenCode.
 *
 * Provides typed fetch wrappers for all backend REST endpoints.
 */

const BACKEND_URL = process.env.NEXT_PUBLIC_BACKEND_URL || "http://localhost:8000";

export interface ApiResponse<T> {
  data: T | null;
  error: string | null;
}

/** Generic fetch wrapper with error handling. */
async function apiFetch<T>(
  path: string,
  options?: RequestInit
): Promise<ApiResponse<T>> {
  try {
    const res = await fetch(`${BACKEND_URL}${path}`, {
      ...options,
      headers: {
        "Content-Type": "application/json",
        ...options?.headers,
      },
    });

    if (!res.ok) {
      const error = await res.text();
      return { data: null, error };
    }

    const data = (await res.json()) as T;
    return { data, error: null };
  } catch (err) {
    return { data: null, error: String(err) };
  }
}

// --- Status ---

export interface StatusResponse {
  status: string;
  agent_ready: boolean;
  version: string;
}

export interface ProjectRootResponse {
  project_root: string;
}

export interface SetProjectRootResponse {
  project_root: string;
  message: string;
}

export const getStatus = () => apiFetch<StatusResponse>("/api/status");

export const getProjectRoot = () => apiFetch<ProjectRootResponse>("/api/project-root");

export const setProjectRoot = (path: string) =>
  apiFetch<SetProjectRootResponse>("/api/project-root", {
    method: "POST",
    body: JSON.stringify({ path }),
  });

// --- Sessions ---

export interface SessionInfo {
  id: string;
  timestamp: string;
  preview: string;
  message_count: number;
}

export interface SessionListResponse {
  sessions: SessionInfo[];
  total: number;
}

export interface SessionDetail {
  id: string;
  timestamp: string;
  project_root: string | null;
  messages: Record<string, unknown>[];
}

export const listSessions = (projectRoot?: string) =>
  apiFetch<SessionListResponse>(
    `/api/sessions${projectRoot ? `?project_root=${encodeURIComponent(projectRoot)}` : ""}`
  );

export const createSession = (projectRoot?: string) =>
  apiFetch<SessionDetail>("/api/sessions", {
    method: "POST",
    body: JSON.stringify({ project_root: projectRoot }),
  });

export const getSession = (id: string) =>
  apiFetch<SessionDetail>(`/api/sessions/${id}`);

export const deleteSession = (id: string) =>
  apiFetch<{ message: string }>(`/api/sessions/${id}`, { method: "DELETE" });

export const clearSession = (id: string) =>
  apiFetch<{ session_id: string; new_session_id: string }>(
    `/api/sessions/${id}/clear`,
    { method: "POST" }
  );

// --- Files ---

export interface FileReadResponse {
  path: string;
  content: string;
  total_lines: number;
}

export interface FileWriteResponse {
  path: string;
  success: boolean;
  message: string;
}

export interface FileEditResponse {
  path: string;
  success: boolean;
  replacements: number;
  message: string;
}

export interface FileTreeResponse {
  path: string;
  tree: string;
  dir_count: number;
  file_count: number;
}

export interface FileLsResponse {
  path: string;
  items: string[];
}

export interface FileGrepResponse {
  pattern: string;
  path: string;
  results: string;
}

export const readFile = (path: string, readRange?: number[]) =>
  apiFetch<FileReadResponse>("/api/files/read", {
    method: "POST",
    body: JSON.stringify({ path, read_range: readRange }),
  });

export const writeFile = (path: string, content: string) =>
  apiFetch<FileWriteResponse>("/api/files/write", {
    method: "POST",
    body: JSON.stringify({ path, content }),
  });

export const editFile = (path: string, oldStr: string, newStr: string) =>
  apiFetch<FileEditResponse>("/api/files/edit", {
    method: "POST",
    body: JSON.stringify({ path, old_str: oldStr, new_str: newStr }),
  });

export const getFileTree = (path?: string, maxDepth = 3) =>
  apiFetch<FileTreeResponse>(
    `/api/files/tree?${path ? `path=${encodeURIComponent(path)}&` : ""}max_depth=${maxDepth}`
  );

export const listDirectory = (path: string, match?: string, ignore?: string) => {
  const params = new URLSearchParams({ path });
  if (match) params.set("match", match);
  if (ignore) params.set("ignore", ignore);
  return apiFetch<FileLsResponse>(`/api/files/ls?${params}`);
};

export const grepFiles = (
  pattern: string,
  path?: string,
  glob?: string,
  outputMode = "files_with_matches"
) =>
  apiFetch<FileGrepResponse>("/api/files/grep", {
    method: "POST",
    body: JSON.stringify({ pattern, path, glob, output_mode: outputMode }),
  });

// --- Memory ---

export interface MemoryStatsResponse {
  short_term_count: number;
  short_term_capacity: number;
  working_count: number;
  working_capacity: number;
  long_term_enabled: boolean;
  user_id: string;
}

export interface MemorySearchResult {
  content: string;
  category: string;
  relevance_score: number;
  created_at: string;
}

export interface MemorySearchResponse {
  results: MemorySearchResult[];
  total: number;
}

export const getMemoryStats = () =>
  apiFetch<MemoryStatsResponse>("/api/memory/stats");

export const searchMemory = (query: string, limit = 5) =>
  apiFetch<MemorySearchResponse>("/api/memory/search", {
    method: "POST",
    body: JSON.stringify({ query, limit }),
  });

export const getMemoryContext = (query: string, maxLength = 2000) =>
  apiFetch<{ context: string }>("/api/memory/context", {
    method: "POST",
    body: JSON.stringify({ query, max_length: maxLength }),
  });
