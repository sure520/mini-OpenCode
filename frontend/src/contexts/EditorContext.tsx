"use client";

import {
  createContext,
  useContext,
  useReducer,
  type Dispatch,
  type ReactNode,
} from "react";

// ── Types ──────────────────────────────────────────────

export interface FileTab {
  path: string;
  language: string;
  modified: boolean;
}

export interface EditorState {
  activeFile: string | null;
  openFiles: FileTab[];
  fileContents: Map<string, string>;
  unsavedFiles: Set<string>;
  refreshCounter: number; // Increment to trigger file tree refresh
}

export type EditorAction =
  | { type: "OPEN_FILE"; path: string; content: string; language: string }
  | { type: "CLOSE_FILE"; path: string }
  | { type: "SET_ACTIVE_FILE"; path: string }
  | { type: "UPDATE_CONTENT"; path: string; content: string }
  | { type: "MARK_SAVED"; path: string }
  | { type: "FILE_TREE_REFRESH" }; // Trigger file tree refresh

// ── Reducer ────────────────────────────────────────────

const initialState: EditorState = {
  activeFile: null,
  openFiles: [],
  fileContents: new Map(),
  unsavedFiles: new Set(),
  refreshCounter: 0,
};

function editorReducer(state: EditorState, action: EditorAction): EditorState {
  switch (action.type) {
    case "OPEN_FILE": {
      const alreadyOpen = state.openFiles.some((f) => f.path === action.path);
      if (alreadyOpen) {
        // Just switch to it
        return { ...state, activeFile: action.path };
      }
      const newTab: FileTab = {
        path: action.path,
        language: action.language,
        modified: false,
      };
      const newContents = new Map(state.fileContents);
      newContents.set(action.path, action.content);
      return {
        ...state,
        activeFile: action.path,
        openFiles: [...state.openFiles, newTab],
        fileContents: newContents,
      };
    }

    case "CLOSE_FILE": {
      const filtered = state.openFiles.filter((f) => f.path !== action.path);
      const newContents = new Map(state.fileContents);
      newContents.delete(action.path);
      const newUnsaved = new Set(state.unsavedFiles);
      newUnsaved.delete(action.path);
      const newActive =
        state.activeFile === action.path
          ? filtered.length > 0
            ? filtered[filtered.length - 1].path
            : null
          : state.activeFile;
      return {
        ...state,
        activeFile: newActive,
        openFiles: filtered,
        fileContents: newContents,
        unsavedFiles: newUnsaved,
      };
    }

    case "SET_ACTIVE_FILE": {
      return { ...state, activeFile: action.path };
    }

    case "UPDATE_CONTENT": {
      const newContents = new Map(state.fileContents);
      newContents.set(action.path, action.content);
      const newUnsaved = new Set(state.unsavedFiles);
      newUnsaved.add(action.path);
      const newFiles = state.openFiles.map((f) =>
        f.path === action.path ? { ...f, modified: true } : f
      );
      return {
        ...state,
        openFiles: newFiles,
        fileContents: newContents,
        unsavedFiles: newUnsaved,
      };
    }

    case "MARK_SAVED": {
      const newUnsaved = new Set(state.unsavedFiles);
      newUnsaved.delete(action.path);
      const newFiles = state.openFiles.map((f) =>
        f.path === action.path ? { ...f, modified: false } : f
      );
      return {
        ...state,
        openFiles: newFiles,
        unsavedFiles: newUnsaved,
      };
    }

    case "FILE_TREE_REFRESH": {
      return {
        ...state,
        refreshCounter: state.refreshCounter + 1,
      };
    }

    default:
      return state;
  }
}

// ── Context ────────────────────────────────────────────

interface EditorContextValue {
  state: EditorState;
  dispatch: Dispatch<EditorAction>;
}

const EditorContext = createContext<EditorContextValue | null>(null);

export function EditorProvider({ children }: { children: ReactNode }) {
  const [state, dispatch] = useReducer(editorReducer, initialState);
  return (
    <EditorContext.Provider value={{ state, dispatch }}>
      {children}
    </EditorContext.Provider>
  );
}

export function useEditor(): EditorContextValue {
  const ctx = useContext(EditorContext);
  if (!ctx) {
    throw new Error("useEditor must be used within an EditorProvider");
  }
  return ctx;
}
