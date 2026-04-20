"use client";

/** Message item component for chat messages with multi-modal support. */
export interface ImageContent {
  type: "image_url";
  image_url: {
    url: string;
    detail?: "auto" | "low" | "high";
  };
}

export interface TextContent {
  type: "text";
  text: string;
}

export type ContentBlock = TextContent | ImageContent;

export interface MessageData {
  id: string;
  role: "user" | "assistant" | "tool";
  content: string | ContentBlock[];
  toolCalls?: { name: string; args: Record<string, unknown> }[];
}

/** Extract text from possibly multi-modal content. */
function extractText(content: string | ContentBlock[]): string {
  if (typeof content === "string") return content;
  return content
    .filter((block): block is TextContent => block.type === "text")
    .map((block) => block.text)
    .join("\n");
}

/** Extract image URLs from multi-modal content. */
function extractImages(content: string | ContentBlock[]): string[] {
  if (typeof content === "string") return [];
  return content
    .filter((block): block is ImageContent => block.type === "image_url")
    .map((block) => block.image_url.url);
}

export default function MessageItem({ message }: { message: MessageData }) {
  const textContent = extractText(message.content);
  const images = extractImages(message.content);

  return (
    <div
      className={`mb-3 rounded-lg p-3 ${
        message.role === "user"
          ? "bg-blue-900/30 ml-8"
          : message.role === "tool"
          ? "bg-gray-800/50 mr-8"
          : "bg-gray-800/30 mr-8"
      }`}
    >
      {/* Role label */}
      <div className="mb-1 text-xs font-medium text-gray-500">
        {message.role === "user"
          ? "You"
          : message.role === "tool"
          ? "Tool"
          : "Assistant"}
      </div>

      {/* Text content */}
      {textContent && (
        <div className="whitespace-pre-wrap text-sm text-gray-300">
          {textContent}
        </div>
      )}

      {/* Image attachments */}
      {images.length > 0 && (
        <div className="mt-2 flex flex-wrap gap-2">
          {images.map((url, index) => (
            <div
              key={index}
              className="group relative overflow-hidden rounded-lg border border-gray-700"
            >
              <img
                src={url}
                alt={`Image ${index + 1}`}
                className="max-h-48 max-w-full rounded-lg object-contain transition-opacity hover:opacity-90"
                onError={(e) => {
                  (e.target as HTMLImageElement).style.display = "none";
                }}
              />
              <div className="absolute bottom-1 right-1 rounded bg-black/60 px-1.5 py-0.5 text-[10px] text-gray-300 opacity-0 transition-opacity group-hover:opacity-100">
                Image {index + 1}
              </div>
            </div>
          ))}
        </div>
      )}

      {/* Tool calls */}
      {message.toolCalls && message.toolCalls.length > 0 && (
        <div className="mt-2 space-y-1">
          {message.toolCalls.map((tc, i) => (
            <div key={i} className="rounded bg-gray-900 p-2 text-xs">
              <span className="font-mono text-yellow-400">{tc.name}</span>
              <pre className="mt-1 text-gray-500">
                {JSON.stringify(tc.args, null, 2)}
              </pre>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
