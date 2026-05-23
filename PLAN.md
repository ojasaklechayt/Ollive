# Ollive — Build Plan

Building an LLM chat app with an inference logging + ingestion pipeline. Strategy: ship a working slice, then layer complexity. Each phase ends with something runnable end-to-end.

---

## Phase 1 — Chatbot Core (multi-provider, streaming)
**Goal:** A working chatbot UI that streams responses from multiple LLM providers. No logging yet.

- FastAPI backend
  - `POST /conversations` — create conversation
  - `GET /conversations` — list
  - `GET /conversations/{id}` — fetch with messages
  - `POST /conversations/{id}/messages` — send user message, **SSE streams assistant reply**
  - `POST /conversations/{id}/cancel` — cancel in-flight stream
- Postgres
  - `conversations(id, title, provider, model, created_at, updated_at)`
  - `messages(id, conversation_id, role, content, created_at)`
- Provider abstraction
  - `BaseProvider.stream(messages, model, api_key) -> AsyncIterator[chunk]`
  - Adapters: Gemini (default, our key), OpenAI, Anthropic (BYO key)
- Provider keys stored in Postgres (encrypted at rest with app-level Fernet key)
  - `provider_keys(id, provider, label, encrypted_key, created_at, last_used_at, is_active)`
  - `GET /settings/providers` — list configured providers (returns masked keys, e.g. `sk-...abcd`)
  - `POST /settings/providers` — add/update a key for a provider
  - `DELETE /settings/providers/{id}` — remove
  - `POST /settings/providers/{id}/test` — make a tiny call to verify the key works
- React + Vite frontend
  - **Settings page**: add/edit/delete provider keys, test connection, see which providers are configured
  - Conversation sidebar (list / new / resume)
  - Streaming chat view with Cancel button
  - Provider/model picker — only shows providers with a saved active key
- Docker Compose: `postgres`, `api`, `web`

**Exit criteria:** Pick provider → chat → response streams token-by-token → cancel mid-stream works → reload page → conversation list persists → resume conversation.

---

## Phase 2 — Logging SDK (in-process wrapper)
**Goal:** Capture inference metadata around every LLM call without affecting chat latency.

- `llm_sdk/` Python package inside the repo
  - Decorator/wrapper around provider calls
  - Captures: provider, model, latency, prompt/completion tokens, status, error, timestamps, session/conversation ID, input/output previews (truncated)
  - For streaming: measures time-to-first-token + total stream duration
- Emits `InferenceEvent` — at this stage, **direct HTTP POST** to an `/ingest` endpoint, fire-and-forget via `asyncio.create_task`
- SDK must never break the chat path (swallow errors, timeout fast)

**Exit criteria:** Every chat turn produces a log; logs visible in DB; chat unaffected if ingestion is down.

---

## Phase 3 — Ingestion Pipeline + Event Bus
**Goal:** Decouple logging from the API via Redis Streams.

- Add `redis` to compose
- SDK switches from HTTP POST → `XADD stream:inference`
- New service: `ingestion-worker`
  - `XREADGROUP` consumer
  - Pydantic validation
  - Persists to `inference_logs` table
  - Dead-letter stream on persistent failure
- Schema: `inference_logs(id, conversation_id, message_id, provider, model, latency_ms, ttft_ms, prompt_tokens, completion_tokens, total_tokens, status, error, input_preview, output_preview, created_at)`

**Exit criteria:** API and worker are independent processes; killing worker doesn't break chat; restarting worker drains the backlog.

---

## Phase 4 — PII Redaction
**Goal:** Strip sensitive data before persisting logs.

- Regex pass: emails, phone numbers, credit cards, SSN-like patterns, API keys
- Optional: spaCy NER for names if time permits
- Runs in ingestion worker before insert
- Add `redacted: bool` and `redaction_types: text[]` columns

**Exit criteria:** Test prompts containing PII land in DB with redactions applied; raw never persisted.

---

## Phase 5 — Metrics Dashboard
**Goal:** Latency / throughput / error visualization.

- `GET /metrics/summary?window=1h&group_by=model`
  - p50/p95/p99 latency, TTFT
  - Requests/min, tokens/min
  - Error rate, error breakdown
- Frontend `/dashboard` route with Recharts
  - Time series: latency + throughput
  - Bar: errors by provider/model
  - Table: recent failures

**Exit criteria:** Generate load → dashboard updates → can spot a slow model.

---

## Phase 6 — Production Polish
**Goal:** Deployable, documented.

- Kubernetes manifests (Deployments, StatefulSet for Postgres, Service, Ingress)
- README: setup, architecture, schema decisions, tradeoffs, what I'd improve
- Architecture notes doc
- Demo recording / screenshots

**Exit criteria:** `docker compose up` works on a fresh machine; k8s manifests apply cleanly; README is enough for someone else to run it.

---

## Cross-cutting principles

- **Each phase runs end-to-end** before starting the next.
- **SDK never blocks chat** — fire-and-forget, error-swallowing, fast timeouts.
- **DB is source of truth** for conversations; Redis is transport only.
- **Streaming everywhere** — SSE to browser, async generators server-side.
- **Cancellation is first-class** — use `asyncio.CancelledError` properly so cancelled requests still log status=cancelled.
