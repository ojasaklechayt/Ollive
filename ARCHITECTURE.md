# Architecture Notes

## System overview

```
Browser
  │
  │ HTTP POST /conversations/{id}/messages
  ▼
FastAPI (api)
  │  InstrumentedProvider wraps the real provider call
  │  Streams SSE chunks back to browser
  │
  ├─► GeminiProvider / OpenAIProvider / AnthropicProvider
  │         (real LLM call — async streaming)
  │
  │  On stream end: emit(InferenceEvent) → asyncio.Queue
  │
  ▼
RedisSink (background task)
  │  XADD stream:inference
  ▼
Redis Streams
  │  XREADGROUP (consumer group: ingestion-workers)
  ▼
Ingestion worker
  │  1. Parse + validate (Pydantic)
  │  2. PII redaction (regex)
  │  3. SQLAlchemy INSERT into inference_logs and commit
  │  4. XACK
  ▼
Postgres
```

---

## Ingestion flow

### 1. Event capture (SDK layer)
`InstrumentedProvider` wraps every `BaseProvider.stream()` call. It uses a monotonic clock to measure:
- **Wall-clock start time** (`started_at`) — recorded before the first LLM API call
- **TTFT** (time-to-first-token) — monotonic delta from request start to the first non-empty chunk
- **Total latency** (`latency_ms`) — monotonic delta from start to stream end
- **Token usage** — read from the provider's final chunk; `total_tokens` is computed as `prompt + completion` when the provider omits it (e.g. Anthropic, OpenAI)
- **Status** — `success`, `error`, or `cancelled` (caught from `asyncio.CancelledError`)

The event is placed on a bounded `asyncio.Queue(maxsize=1024)` via `put_nowait`. If the queue is full the event is dropped and a warning is logged — the chat path is never blocked.

### 2. Transport to Redis (`RedisSink`)
A single background `asyncio.Task` (started in FastAPI's `lifespan`) drains the queue and calls `XADD stream:inference {"event": <json>}` for each event. XADD failures are logged but do not crash the worker — the event is lost (acceptable: metrics are best-effort, chat is not).

### 3. Worker consumption
The worker runs as a separate container. It:
1. Creates the consumer group (`XGROUP CREATE ... $ MKSTREAM`) on startup; tolerates `BUSYGROUP` if it already exists.
2. Calls `XREADGROUP GROUP ingestion-workers worker-<hostname> COUNT 10 BLOCK 2000 STREAMS stream:inference >` in a tight loop.
3. For each message: parse → redact → insert → `XACK`.
4. On parse failure: writes to `stream:inference:dead` (dead-letter) and ACKs the original.
5. On DB failure: does **not** ACK — the message will be reclaimed by `XAUTOCLAIM` after 60 s idle, enabling retry.

### 4. At-least-once delivery and idempotency
- Redis Streams consumer groups guarantee at-least-once delivery: if the worker crashes after INSERT but before XACK, the message will be redelivered.
- `INSERT ... ON CONFLICT (event_id) DO NOTHING` makes every insert idempotent — redelivery is safe.

---

## Logging strategy

### What is logged
Every LLM call produces exactly one `InferenceEvent` regardless of outcome:

| Field | Purpose |
|---|---|
| `event_id` | Client-generated UUID; idempotency key |
| `conversation_id` / `message_id` | Link logs back to chat history |
| `provider` / `model` | Breakdown axis for metrics |
| `status` | `success` \| `error` \| `cancelled` |
| `latency_ms` / `ttft_ms` | Latency and time-to-first-token |
| `prompt_tokens` / `completion_tokens` / `total_tokens` | Cost and throughput tracking |
| `error_type` / `error_message` | Exception class + truncated message |
| `input_preview` / `output_preview` | First 500 chars of user prompt / assistant reply, PII-redacted |
| `redacted` / `redaction_types` | Whether PII was found and which types |

### What is NOT logged
- Full prompt or full response (only 500-char previews)
- Raw API keys
- PII in plaintext — always redacted before persistence

### PII redaction
Applied in the worker (not the API) to keep the hot path fast. Five regex patterns:
- **Email** — `[EMAIL]`
- **Phone** — `[PHONE]` (US + international)
- **Credit card** — `[CREDIT_CARD]` (16-digit with optional separators)
- **SSN** — `[SSN]` (`\d{3}-\d{2}-\d{4}`)
- **API key** — `[API_KEY]` (common prefixes like `sk-`, `bearer`, `token` + 16+ char suffix)

Redaction is recorded in `redacted: bool` and `redaction_types: text[]` so downstream queries can audit coverage.

### Fire-and-forget guarantee
The SDK emits events asynchronously. The `AsyncQueueDispatcher` ensures:
- `emit()` always returns immediately (bounded queue, drop-on-full)
- The background worker catches and logs all exceptions — nothing propagates to the chat path
- On shutdown, the dispatcher drains the queue with a 5-second timeout before exiting

---

## Scaling considerations

### API tier
- FastAPI + asyncio: a single process handles hundreds of concurrent SSE streams comfortably.
- Horizontal scaling: add replicas behind a load balancer. The `asyncio.Queue` + `RedisSink` are per-process — each replica has its own queue draining to the shared Redis stream. No coordination needed.
- Session state: none. All state is in Postgres. Any replica can serve any request.

### Ingestion worker
- Redis consumer groups support multiple workers reading from the same stream concurrently. Spin up N worker containers — Redis distributes messages across them automatically.
- Each worker uses a SQLAlchemy async engine with the `asyncpg` driver. The worker commits each insert before acknowledging its Redis entry.
- `XAUTOCLAIM` handles worker failures: messages idle for >60 s are reclaimed by the next available worker.

### Redis Streams
- Every `XADD` call uses approximate trimming (`MAXLEN ~100000` by default). The default of **100 000** entries is chosen to safely exceed the 60 s `XAUTOCLAIM` recovery window: even at 1 000 events/s the stream holds at least 100 s of data, ensuring in-flight messages are never evicted before a recovering worker can reclaim them.
- Tune the cap via the `REDIS_STREAM_MAXLEN` environment variable (integer, must be > 0). Set it lower to reduce Redis memory use in low-throughput deployments; set it higher if your `XAUTOCLAIM` idle timeout is extended or your event rate is very high. The value is read once at API startup from `app.config.Settings.redis_stream_maxlen`.
- For very high throughput, shard into multiple streams by provider or conversation prefix.

### Postgres
- Current schema has appropriate indexes for all dashboard queries (`started_at DESC`, `conversation_id`, `(provider, model, started_at DESC)`, partial index on errors).
- For large volumes, partition `inference_logs` by `started_at` (monthly or weekly) so old-data queries and vacuums don't touch recent partitions.
- Read replicas can serve the metrics API without touching the write path.

### What doesn't scale today
- The `asyncio.Queue` in the SDK is in-process and in-memory — events are lost if the API process crashes between `XADD` and the LLM response completing. Acceptable for metrics; not for billing.
- No backpressure from Redis to the API — if Redis is slow, the queue fills and events are dropped.

---

## Failure handling assumptions

| Failure | Behaviour | Recovery |
|---|---|---|
| Redis down during XADD | `RedisSink.send()` catches the exception, logs a warning, drops the event | Redis restarts; future events flow normally. In-flight dropped events are not replayed |
| Worker crashes mid-insert (before XACK) | Message stays in the Pending Entries List (PEL) | `XAUTOCLAIM` reclaims it after 60 s; idempotent insert prevents double-write |
| Unparseable message | Written to `stream:inference:dead`, original ACKed | Dead-letter can be inspected and replayed manually |
| Postgres down (worker) | INSERT fails; worker does not ACK | Message stays in PEL, retried on reconnect; worker logs the error and continues processing other messages |
| API process restart | In-memory queue is lost | Events in-flight at restart time are dropped. The lifespan `stop()` drains with a 5 s timeout to minimise loss |
| Provider API error during streaming | `InstrumentedProvider` catches the exception, sets `status=error`, emits the event with `error_type` populated | Chat returns an error SSE event; log row records the failure |
| Queue overflow (>1024 events) | `emit()` drops the event, increments `dispatcher.dropped` counter, logs a warning | Operator alert on `dropped > 0`; root cause is usually a slow Redis or very high request rate |
| Duplicate event delivery | `ON CONFLICT (event_id) DO NOTHING` | Second insert is a no-op; no duplicate rows |
