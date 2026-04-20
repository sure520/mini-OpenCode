import type { Metadata } from "next";
import { JetBrains_Mono, DM_Sans } from "next/font/google";
import { CopilotKit } from "@copilotkit/react-core";
import "@copilotkit/react-core/v2/styles.css";
import "./globals.css";
import { EditorProvider } from "@/contexts/EditorContext";
import { ChatProvider } from "@/contexts/ChatContext";
import { PanelProvider } from "@/contexts/PanelContext";
import { TerminalProvider } from "@/contexts/TerminalContext";

const jetbrainsMono = JetBrains_Mono({
  variable: "--font-jetbrains-mono",
  subsets: ["latin"],
  display: "swap",
});

const dmSans = DM_Sans({
  variable: "--font-dm-sans",
  subsets: ["latin"],
  display: "swap",
});

export const metadata: Metadata = {
  title: "mini-OpenCode",
  description: "AI Coding Agent with CopilotKit",
};

export default function RootLayout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  return (
    <html
      lang="en"
      className={`${jetbrainsMono.variable} ${dmSans.variable} h-full`}
    >
      <body
        className="min-h-full flex flex-col"
        style={{ fontFamily: "var(--font-dm-sans), sans-serif" }}
      >
        <CopilotKit runtimeUrl="/api/copilotkit" agent="coding_agent">
          <EditorProvider>
            <ChatProvider>
              <PanelProvider>
                <TerminalProvider>
                  {children}
                </TerminalProvider>
              </PanelProvider>
            </ChatProvider>
          </EditorProvider>
        </CopilotKit>
      </body>
    </html>
  );
}
