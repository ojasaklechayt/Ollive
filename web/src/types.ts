export interface Conversation {
  id: string;
  title: string | null;
  provider: string;
  model: string;
  created_at: string;
  updated_at: string;
}

export interface Message {
  id: string;
  conversation_id: string;
  role: "user" | "assistant" | "system";
  content: string;
  created_at: string;
}

export interface ConversationWithMessages extends Conversation {
  messages: Message[];
}

export interface ProviderKey {
  provider: string;
  key_hint: string;
  is_active: boolean;
  created_at: string;
  updated_at: string;
  last_used_at: string | null;
}

export interface GroupStat {
  group: string;
  total_requests: number;
  error_count: number;
  total_tokens: number;
  p50_latency_ms: number | null;
  p95_latency_ms: number | null;
}

export interface TimeseriesPoint {
  bucket: string;
  requests: number;
  errors: number;
  p95_latency_ms: number | null;
  total_tokens: number;
}

export interface RecentFailure {
  event_id: string;
  conversation_id: string;
  provider: string;
  model: string;
  status: string;
  error_type: string | null;
  error_message: string | null;
  latency_ms: number;
  started_at: string | null;
}

export interface MetricsSummary {
  window: string;
  group_by: string;
  total_requests: number;
  error_count: number;
  error_rate: number;
  requests_per_min: number;
  tokens_per_min: number;
  p50_latency_ms: number | null;
  p95_latency_ms: number | null;
  p99_latency_ms: number | null;
  p50_ttft_ms: number | null;
  p95_ttft_ms: number | null;
  by_group: GroupStat[];
  errors_by_type: { error_type: string; count: number }[];
  recent_failures: RecentFailure[];
  timeseries: TimeseriesPoint[];
}

export const PROVIDER_MODELS: Record<string, string[]> = {
  gemini: ["gemini-2.5-flash", "gemini-2.5-pro", "gemini-2.0-flash"],
  openai: ["gpt-4o", "gpt-4o-mini", "gpt-4-turbo"],
  anthropic: ["claude-opus-4-7", "claude-sonnet-4-6", "claude-haiku-4-5-20251001"],
};
