import { useEffect, useRef } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import type { Message } from "../types";

interface Props {
  messages: Message[];
  streamingContent?: string;
}

function MarkdownContent({ content }: { content: string }) {
  return (
    <ReactMarkdown
      remarkPlugins={[remarkGfm]}
      components={{
        p: ({ children }) => <p className="mb-2 last:mb-0">{children}</p>,
        code: ({ children, className }) => {
          const isBlock = className?.startsWith("language-");
          return isBlock ? (
            <code className="block bg-black/10 rounded px-2 py-1 text-xs font-mono overflow-x-auto whitespace-pre my-1">
              {children}
            </code>
          ) : (
            <code className="bg-black/10 rounded px-1 text-xs font-mono">{children}</code>
          );
        },
        pre: ({ children }) => <pre className="my-2">{children}</pre>,
        ul: ({ children }) => <ul className="list-disc pl-4 mb-2 space-y-0.5">{children}</ul>,
        ol: ({ children }) => <ol className="list-decimal pl-4 mb-2 space-y-0.5">{children}</ol>,
        strong: ({ children }) => <strong className="font-semibold">{children}</strong>,
        a: ({ href, children }) => (
          <a href={href} className="underline opacity-80 hover:opacity-100" target="_blank" rel="noreferrer">
            {children}
          </a>
        ),
      }}
    >
      {content}
    </ReactMarkdown>
  );
}

export default function MessageList({ messages, streamingContent }: Props) {
  const bottomRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, streamingContent]);

  return (
    <div className="flex-1 overflow-y-auto px-4 py-4 space-y-4">
      {messages.map((msg) => (
        <div
          key={msg.id}
          className={`flex ${msg.role === "user" ? "justify-end" : "justify-start"}`}
        >
          <div
            className={`max-w-[75%] rounded-2xl px-4 py-2 text-sm ${
              msg.role === "user"
                ? "bg-olive-600 text-white whitespace-pre-wrap"
                : "bg-gray-100 text-gray-900"
            }`}
          >
            {msg.role === "user" ? msg.content : <MarkdownContent content={msg.content} />}
          </div>
        </div>
      ))}
      {streamingContent !== undefined && (
        <div className="flex justify-start">
          <div className="max-w-[75%] rounded-2xl px-4 py-2 text-sm bg-gray-100 text-gray-900">
            {streamingContent
              ? <MarkdownContent content={streamingContent} />
              : <span className="animate-pulse">▋</span>}
          </div>
        </div>
      )}
      <div ref={bottomRef} />
    </div>
  );
}
