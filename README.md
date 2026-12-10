# Ollive

A multi-provider LLM chatbot with token-by-token streaming, an event-driven inference logging pipeline, PII redaction, and a real-time metrics dashboard.

---

## Demo

[![Watch the demo](https://img.youtube.com/vi/P61TrKIgnLs/maxresdefault.jpg)](https://www.youtube.com/watch?v=P61TrKIgnLs)

---

## Setup

### Prerequisites
- Docker + Docker Compose v2
- API key for at least one provider (Gemini, OpenAI, or Anthropic)

### One-command start

```bash
cp .env.example .env
docker compose up --build
```

| Service | URL |
|---|---|
| Web UI | http://localhost:5173 |
| API + Swagger docs | http://localhost:8000/docs |
| Postgres | localhost:5432 (user: `postgres`, db: `ollive`) |
| Redis | localhost:6379 |

First boot: ~2 min (image pulls + dependency install). Subsequent starts are fast.

### Usage

1. Open **http://localhost:5173/settings**
2. Paste an API key for Gemini, OpenAI, or Anthropic and click **Save**
3. Click **Test** to verify the key is accepted
4. Go to **Chat**, pick a provider + model, and start a conversation
5. Go to **Dashboard** to see live latency / throughput / error metrics

---

## Architecture overview

```
┌─────────────────────┐
│   web (React+Vite)  │
│   /chat             │
│   /settings         │
│   /dashboard        │
└──────────┬──────────┘
           │ HTTP + SSE
           ▼
┌─────────────────────────────────────────────────────┐
│  api (FastAPI)                                      │
│  ┌────────────────────────────────────┐             │
│  │ InstrumentedProvider               │             │
│  │  ↳ GeminiProvider                 │             │
│  │  ↳ OpenAIProvider                 │  XADD       │
│  │  ↳ AnthropicProvider              │ ────────►   │
│  └────────────────────────────────────┘             │
│  AsyncQueueDispatcher → RedisSink                   │
└─────────────────────────────────────────────────────┘
           │                     │
     asyncpg                 Redis Streams
           │               stream:inference
           │                     │ XREADGROUP
           ▼                     ▼
┌──────────────────┐   ┌─────────────────────────┐
│  Postgres (db)   │◄──│  worker (ingestion)      │
│  conversations   │   │  PII redaction           │
│  messages        │   │  → inference_logs INSERT │
│  provider_keys   │   └─────────────────────────┘
│  inference_logs  │
└──────────────────┘
```

**Flow in words:**
1. Browser sends a message over HTTP; API streams the assistant reply back as SSE.
2. Each LLM call is wrapped by `InstrumentedProvider` which measures latency, TTFT, token usage, and status.
3. On stream end (success, error, or cancel) the SDK emits an `InferenceEvent` to a bounded `asyncio.Queue` — fire-and-forget, never blocks the chat path.
4. A background `RedisSink` drains the queue with `XADD` into `stream:inference`.
5. The ingestion worker consumes via `XREADGROUP`, applies PII regex redaction, and writes to `inference_logs`.
6. The metrics API aggregates `inference_logs` and the dashboard polls it.

---

## Schema design decisions

### Tables

```sql
-- Chat sessions
create table conversations (
  id         uuid primary key default gen_random_uuid(),
  title      text,
  provider   text not null,
  model      text not null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()   -- bumped on every assistant reply
);

-- Individual turns
create table messages (
  id              uuid primary key default gen_random_uuid(),
  conversation_id uuid not null references conversations(id) on delete cascade,
  role            text not null check (role in ('user','assistant','system')),
  content         text not null,
  created_at      timestamptz not null default now()
);
create index ix_messages_conversation_created on messages (conversation_id, created_at);

-- LLM provider API keys
create table provider_keys (
  provider     text primary key,          -- 'gemini' | 'openai' | 'anthropic'
  api_key      text not null,             -- plaintext (known limitation; see tradeoffs)
  key_hint     text not null,             -- last 4 chars, shown in UI
  is_active    boolean not null default true,
  created_at   timestamptz not null default now(),
  updated_at   timestamptz not null default now(),
  last_used_at timestamptz
);

-- Inference telemetry written by the ingestion worker
create table inference_logs (
  event_id          uuid primary key,     -- client-generated; makes upserts idempotent
  conversation_id   uuid not null,
  message_id        uuid not null,
  provider          text not null,
  model             text not null,
  status            text not null check (status in ('success','error','cancelled')),
  started_at        timestamptz not null,
  ended_at          timestamptz not null,
  latency_ms        integer not null,
  ttft_ms           integer,              -- null on error before first chunk
  prompt_tokens     integer,
  completion_tokens integer,
  total_tokens      integer,
  error_type        text,
  error_message     text,
  input_preview     text not null,        -- first 500 chars, PII-redacted
  output_preview    text not null,        -- first 500 chars, PII-redacted
  redacted          boolean not null default false,
  redaction_types   text[],              -- e.g. ['email','phone']
  sdk_version       text not null,
  created_at        timestamptz not null default now()
);
create index on inference_logs (started_at desc);
create index on inference_logs (conversation_id);
create index on inference_logs (provider, model, started_at desc);
create index on inference_logs (status) where status <> 'success';
```

### Key decisions

| Decision | Rationale |
|---|---|
| UUID PKs everywhere | Avoids serial-ID leakage and enables client-side ID generation for idempotency |
| `ON CONFLICT (event_id) DO NOTHING` | At-least-once delivery from Redis Streams means duplicates are possible; idempotent upsert is the safest resolution |
| No FK from `inference_logs` → `conversations` | Logs outlive their conversations; decoupling also means the worker never needs to join across tables |
| Composite index on `(conversation_id, created_at)` | Drives the "load full history" query without a sequential scan |
| Partial index on `status <> 'success'` | Errors are rare; this index makes the "recent failures" dashboard query fast without bloating the happy-path index |
| `provider` as primary key in `provider_keys` | One key per provider is intentional — simplifies the settings UI and avoids stale-key ambiguity |
| `updated_at` on `conversations` | Lets the sidebar sort by "most recently active" with a single index scan |
| Role check constraint in DB | Defensive — bad data from a client bug or migration mistake is rejected at the database layer |

---

## Tradeoffs made

| Tradeoff | Decision | Why |
|---|---|---|
| API keys stored in plaintext | Deferred encryption | Keeps Phase 1 simple; documented as known gap; easy to add Fernet encryption later |
| No auth / single-user | No auth | Demo scope; adding auth would require user table, JWT, and session handling — disproportionate for the task |
| PII redaction is regex-only | No NER (spaCy, etc.) | Regex covers the most dangerous patterns (credit cards, SSNs, emails, phone numbers, API keys) with zero runtime dependencies; NER would add ~500 MB to the worker image |
| Custom metrics endpoint vs Prometheus | Custom `GET /metrics/summary` | No extra infra needed; Prometheus/Grafana would be the right call for production |
| asyncio queue in SDK (bounded 1024) | Drop-on-overflow | The chat path must never stall; a small, bounded queue with drop-on-full is the safest default. Dropped events are counted and logged |
| Redis Streams over Kafka | Redis | Kafka is operationally heavier; Redis Streams gives consumer groups, dead-lettering, and XAUTOCLAIM with a much simpler deployment |
| HTTP ingest fallback retained | Dual path | `POST /ingest` is kept for local testing without Redis; in production only the Redis path is wired up |
| Tailwind v4 (CSS-first) | Adopted | v4's `@tailwindcss/vite` plugin eliminates `postcss.config.js` and `tailwind.config.js` boilerplate |

---

## What I'd improve with more time

- **Encrypt provider keys at rest** — Fernet symmetric encryption, key in env var
- **Authentication + multi-tenancy** — JWT-based auth, per-user conversations
- **Horizontal worker scaling** — Multiple worker replicas share the same Redis consumer group; Postgres connection pooling via PgBouncer or `asyncpg` pool
- **spaCy NER in redaction** — Catch person names and org names that regexes miss
- **Prometheus + Grafana** — Replace the custom metrics endpoint with standard instrumentation
- **Streaming token budget** — Surface remaining context window to the user
- **Rate limiting** — Per-provider token budget enforcement
- **E2E tests** — Playwright for the chat flow; pytest fixtures for the ingestion pipeline

---

## Project structure

```
ollive/
├── docker-compose.yml
├── .env.example
├── sdk/                        # llm_sdk Python package (shared by api + worker)
│   └── llm_sdk/
│       ├── events.py           # InferenceEvent Pydantic schema
│       ├── instrumented.py     # InstrumentedProvider wrapper + TTFT / token capture
│       ├── previews.py         # safe truncation helper
│       └── transport.py        # AsyncQueueDispatcher + EventSink protocol
├── persistence/                # Shared SQLAlchemy inference-log model and insert
├── api/                        # FastAPI backend (uv)
│   ├── Dockerfile
│   ├── app/
│   │   ├── main.py             # lifespan: start/stop SDK dispatcher
│   │   ├── config.py           # pydantic-settings env loader
│   │   ├── redis_sink.py       # RedisSink — XADD to stream:inference
│   │   ├── sdk_setup.py        # dispatcher singleton
│   │   ├── providers/          # BaseProvider ABC + Gemini / OpenAI / Anthropic adapters
│   │   ├── routes/             # conversations, settings, ingest, metrics
│   │   ├── usecases/           # business logic layer
│   │   └── db/                 # models, engine, session, repositories
│   └── migrations/             # Alembic revisions
├── worker/                     # Ingestion worker (SQLAlchemy + redis-py)
│   └── worker/
│       ├── main.py             # XREADGROUP consumer loop + XAUTOCLAIM
│       ├── db.py               # Transaction for writing each inference log
│       ├── redaction.py        # PII regex pass
│       └── config.py
└── web/                        # React 18 + Vite 5 + Tailwind v4 (pnpm)
    └── src/
        ├── pages/              # Chat, Settings, Dashboard
        ├── components/         # ConversationList, MessageList, Composer, ProviderPicker
        ├── api.ts              # typed fetch wrappers
        └── types.ts
```

---

## Common commands

| Action | Command |
|---|---|
| Stop everything | `docker compose down` |
| Stop + wipe DB | `docker compose down -v` |
| Rebuild after dep change | `docker compose up --build` |
| Tail API logs | `docker compose logs -f api` |
| Tail worker logs | `docker compose logs -f worker` |
| Shell into API | `docker compose exec api bash` |
| Add Python dep | `docker compose exec api uv add <pkg>` |
| Run migration | `docker compose exec api uv run alembic upgrade head` |
| New migration | `docker compose exec api uv run alembic revision --autogenerate -m "msg"` |
| Add JS dep | `docker compose exec web pnpm add <pkg>` |
| psql | `docker compose exec db psql -U postgres -d ollive` |
| Redis CLI | `docker compose exec redis redis-cli` |
| Check stream depth | `docker compose exec redis redis-cli XLEN stream:inference` |
