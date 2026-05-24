const BASE = import.meta.env.VITE_API_URL ?? "http://localhost:8000";

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    headers: { "Content-Type": "application/json", ...init?.headers },
    ...init,
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail ?? "Request failed");
  }
  return res.json() as Promise<T>;
}

import type { Conversation, ConversationWithMessages, MetricsSummary, ProviderKey } from "./types";

export const api = {
  conversations: {
    list: () => req<Conversation[]>("/conversations"),
    create: (provider: string, model: string, title?: string) =>
      req<Conversation>("/conversations", {
        method: "POST",
        body: JSON.stringify({ provider, model, title }),
      }),
    get: (id: string) => req<ConversationWithMessages>(`/conversations/${id}`),
    delete: (id: string) =>
      fetch(`${BASE}/conversations/${id}`, { method: "DELETE" }),
    sendMessage: (id: string, content: string) =>
      `${BASE}/conversations/${id}/messages?content=${encodeURIComponent(content)}`,
    cancel: (id: string) =>
      req<{ cancelled: boolean }>(`/conversations/${id}/cancel`, { method: "POST" }),
  },
  providers: {
    list: () => req<ProviderKey[]>("/settings/providers"),
    upsert: (provider: string, api_key: string) =>
      req<ProviderKey>(`/settings/providers/${provider}`, {
        method: "PUT",
        body: JSON.stringify({ api_key }),
      }),
    delete: (provider: string) =>
      fetch(`${BASE}/settings/providers/${provider}`, { method: "DELETE" }),
    test: (provider: string) =>
      req<{ ok: boolean }>(`/settings/providers/${provider}/test`, { method: "POST" }),
  },
  metrics: {
    summary: (window = "1h", groupBy = "model") =>
      req<MetricsSummary>(`/metrics/summary?window=${window}&group_by=${groupBy}`),
  },
};
