import { useEffect, useRef, useState, useCallback } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { api } from "../api";
import type { ConversationWithMessages, Message } from "../types";
import ConversationList from "../components/ConversationList";
import MessageList from "../components/MessageList";
import Composer from "../components/Composer";
import ProviderPicker from "../components/ProviderPicker";
import { extractCompleteEvents } from "../lib/sseBuffer";

export default function Chat() {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const [conv, setConv] = useState<ConversationWithMessages | null>(null);
  const [streaming, setStreaming] = useState(false);
  const [streamText, setStreamText] = useState("");
  const [streamError, setStreamError] = useState<string | null>(null);
  const [listRefresh, setListRefresh] = useState(0);
  const esRef = useRef<EventSource | null>(null);

  useEffect(() => {
    if (!id) {
      setConv(null);
      return;
    }
    api.conversations.get(id).then(setConv).catch(console.error);
  }, [id]);

  const stopStream = useCallback(() => {
    if (esRef.current) {
      esRef.current.close();
      esRef.current = null;
    }
    setStreaming(false);
  }, []);

  async function handleCancel() {
    if (id) {
      stopStream();
      await api.conversations.cancel(id);
      // Refresh to get partial content
      api.conversations.get(id).then(setConv).catch(console.error);
      setStreamText("");
    }
  }

  async function handleNewConversation(provider: string, model: string) {
    const newConv = await api.conversations.create(provider, model);
    setListRefresh((n) => n + 1);
    navigate(`/chat/${newConv.id}`);
  }

  async function handleSend(content: string) {
    if (!id || !conv) return;
    stopStream();
    setStreamText("");
    setStreamError(null);
    setStreaming(true);

    // Optimistically add the user message to the list
    const tempUserMsg: Message = {
      id: crypto.randomUUID(),
      conversation_id: id,
      role: "user",
      content,
      created_at: new Date().toISOString(),
    };
    setConv((prev) => prev ? { ...prev, messages: [...prev.messages, tempUserMsg] } : prev);

    const url = `${import.meta.env.VITE_API_URL ?? "http://localhost:8000"}/conversations/${id}/messages`;
    const res = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ content }),
    });

    if (!res.ok || !res.body) {
      setStreaming(false);
      return;
    }

    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    let accText = "";
    let currentMsgId = "";

    function processEvents(buf: string): string {
      const { events, remaining } = extractCompleteEvents(buf);
      for (const { eventType, data } of events) {
        try {
          const parsed = JSON.parse(data);
          if (eventType === "chunk") {
            accText += parsed.delta ?? "";
            currentMsgId = parsed.message_id ?? "";
            setStreamText(accText);
          } else if (eventType === "done" || eventType === "error") {
            break;
          }
        } catch {
          setStreamError("Stream error: received a malformed event.");
        }
      }
      return remaining;
    }

    try {
      while (true) {
        const { done, value } = await reader.read();

        if (done) {
          // Flush any bytes held by the decoder and process the final event block
          buffer += decoder.decode();
          processEvents(buffer + "\n\n");
          break;
        }

        buffer += decoder.decode(value, { stream: true });
        buffer = processEvents(buffer);
      }
    } catch {
      // stream ended or cancelled
    } finally {
      setStreaming(false);
      setStreamText("");
      // Reload conversation to get persisted messages
      const updated = await api.conversations.get(id);
      setConv(updated);
      setListRefresh((n) => n + 1);
      void currentMsgId; // assigned in processEvents above
    }
  }

  return (
    <div className="flex h-full overflow-hidden">
      <ConversationList onNew={() => navigate("/chat")} refresh={listRefresh} />
      <div className="flex flex-1 flex-col overflow-hidden">
        {!id ? (
          <ProviderPicker onStart={handleNewConversation} />
        ) : !conv ? (
          <div className="flex flex-1 items-center justify-center text-gray-400 text-sm">
            Loading…
          </div>
        ) : (
          <>
            <div className="border-b border-gray-200 px-4 py-2 text-xs text-gray-500 shrink-0">
              {conv.title ?? `${conv.provider} / ${conv.model}`}
            </div>
            <MessageList
              messages={conv.messages}
              streamingContent={streaming ? streamText : undefined}
            />
            {streamError && (
              <div className="mx-4 mb-2 rounded-md border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700 shrink-0">
                {streamError}
              </div>
            )}
            <Composer
              onSend={handleSend}
              onCancel={handleCancel}
              streaming={streaming}
            />
          </>
        )}
      </div>
    </div>
  );
}
