import { useState, useRef } from "react";

interface Props {
  onSend: (content: string) => void;
  onCancel: () => void;
  streaming: boolean;
  disabled?: boolean;
}

export default function Composer({ onSend, onCancel, streaming, disabled }: Props) {
  const [text, setText] = useState("");
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  function handleSend() {
    const trimmed = text.trim();
    if (!trimmed || streaming) return;
    setText("");
    onSend(trimmed);
  }

  function handleKeyDown(e: React.KeyboardEvent) {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      handleSend();
    }
  }

  return (
    <div className="border-t border-gray-200 bg-white px-4 py-3">
      <div className="flex items-end gap-2 rounded-xl border border-gray-300 bg-white px-3 py-2 focus-within:border-olive-500 focus-within:ring-1 focus-within:ring-olive-500">
        <textarea
          ref={textareaRef}
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={handleKeyDown}
          placeholder="Message…"
          disabled={disabled || streaming}
          rows={1}
          className="flex-1 resize-none bg-transparent text-sm outline-none placeholder:text-gray-400 max-h-40 overflow-y-auto"
          style={{ fieldSizing: "content" } as React.CSSProperties}
        />
        {streaming ? (
          <button
            onClick={onCancel}
            className="shrink-0 rounded-lg bg-red-500 px-3 py-1 text-xs font-medium text-white hover:bg-red-600 transition-colors"
          >
            Stop
          </button>
        ) : (
          <button
            onClick={handleSend}
            disabled={!text.trim() || disabled}
            className="shrink-0 rounded-lg bg-olive-600 px-3 py-1 text-xs font-medium text-white hover:bg-olive-700 disabled:opacity-40 transition-colors"
          >
            Send
          </button>
        )}
      </div>
      <p className="mt-1 text-xs text-gray-400">Enter to send · Shift+Enter for newline</p>
    </div>
  );
}
