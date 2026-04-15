import { CopilotSidebar } from "@copilotkit/react-ui";
import CodeEditor from "@/components/editor/CodeEditor";
import TerminalView from "@/components/terminal/TerminalView";
import TodoPanel from "@/components/todo/TodoPanel";

export default function Home() {
  return (
    <div className="flex h-screen overflow-hidden">
      {/* Left: CopilotKit Chat Sidebar */}
      <CopilotSidebar
        labels={{
          title: "mini-OpenCode",
          initial: "Hi! I'm your AI coding assistant. How can I help?",
        }}
        className="!w-[380px] !min-w-[320px] !max-w-[500px]"
      />

      {/* Right: Main workspace */}
      <div className="flex flex-1 flex-col overflow-hidden">
        {/* Header */}
        <header className="flex items-center justify-between border-b border-gray-800 bg-gray-900 px-4 py-2">
          <div className="flex items-center gap-2">
            <h1 className="text-sm font-semibold text-gray-200">
              mini-OpenCode
            </h1>
            <span className="text-xs text-gray-500">AI Coding Agent</span>
          </div>
          <div className="flex items-center gap-2">
            <span className="rounded bg-gray-800 px-2 py-1 text-xs text-gray-400">
              {process.cwd?.() || "workspace"}
            </span>
          </div>
        </header>

        {/* Editor area */}
        <div className="flex-1 overflow-hidden border-b border-gray-800">
          <CodeEditor />
        </div>

        {/* Bottom panel: Terminal / Todo tabs */}
        <div className="flex h-[280px] min-h-[150px] flex-col overflow-hidden">
          <TabPanel />
        </div>
      </div>
    </div>
  );
}

/** Bottom tab panel with Terminal and Todo views. */
function TabPanel() {
  return (
    <div className="flex h-full flex-col">
      {/* Tab headers */}
      <div className="flex border-b border-gray-800 bg-gray-900">
        <TabButton label="Terminal" active />
        <TabButton label="Todo" />
      </div>
      {/* Tab content */}
      <div className="flex-1 overflow-hidden">
        <TerminalView />
      </div>
    </div>
  );
}

/** A single tab button. */
function TabButton({
  label,
  active = false,
}: {
  label: string;
  active?: boolean;
}) {
  return (
    <button
      className={`px-4 py-1.5 text-xs font-medium transition-colors ${
        active
          ? "border-b-2 border-blue-500 text-blue-400"
          : "text-gray-500 hover:text-gray-300"
      }`}
    >
      {label}
    </button>
  );
}
