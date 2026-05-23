# Phase 2 — Logging SDK + First-Pass Ingestion

**Goal:** Wrap every LLM call with an instrumentation SDK that emits structured `InferenceEvent`s to an `/ingest` endpoint without affecting chat latency or correctness. Persist events to a new `inference_logs` table.

Phase 2 deliberately keeps transport as **HTTP** (same FastAPI app). Redis Streams + separate worker land in Phase 3.

---

## Pre-implementation research

Before coding Phase 2, refresh on these:

| Topic | Why | Where |
|---|---|---|
| `httpx.AsyncClient` lifecycle | Reused client, connection pooling, timeouts for fire-and-forget | `www.python-httpx.org/async/` |
| `asyncio.Queue` patterns | Bounded queue, drop-on-full, single-consumer worker | Python `asyncio` docs |
| FastAPI background tasks vs lifespan workers | Why we want a `lifespan`-managed worker task, not `BackgroundTasks` | `fastapi.tiangolo.com/advanced/events/` |
| uv path/workspace deps | Installing `sdk/` into `api/` via local path or workspace | `docs.astral.sh/uv/concepts/workspaces/` |
| Provider streaming usage payloads | TTFT vs total latency; which final-chunk fields carry token counts | provider docs (rechecked) |
| Pydantic v2 discriminated unions | Cleanly modeling event status variants | `docs.pydantic.dev/latest/concepts/unions/` |

---

## Layers added in Phase 2

| # | Layer | Lives in | Responsibility |
|---|---|---|---|
| 9 | Instrumentation (SDK) | `sdk/llm_sdk/instrumented.py` | Wraps a `BaseProvider`, captures metrics around `.stream()` |
| 10 | Event schema | `sdk/llm_sdk/events.py` | Canonical `InferenceEvent` Pydantic model |
| 11 | Transport | `sdk/llm_sdk/transport.py` | Bounded `asyncio.Queue` + single worker → HTTP POST `/ingest` |
| 12 | Failure isolation | inside transport | Timeouts, error swallow, drop-on-overflow |
| 13 | Ingestion API | `api/app/routes/ingest.py` | Validate + persist `InferenceEvent`s |
| 14 | Metadata extraction | inside ingestion handler | Preview truncation, derived fields, status normalization |
| 15 | Persistence extension | new Alembic migration | `inference_logs` table |

---

## Architecture (Phase 2)

```
            ┌──────────────────────────────────────────────────┐
            │  FastAPI api                                     │
            │                                                  │
   SSE ───► │  /conversations/.../messages                     │
            │        │                                         │
            │        ▼                                         │
            │  ProviderRegistry ──► InstrumentedProvider ──┐   │
            │                            │                 │   │
            │                            ▼                 │   │
            │                       real Provider.stream() │   │
            │                            │                 │   │
            │   on chunks / done / error / cancel:         │   │
            │                            │                 │   │
            │                            ▼                 │   │
            │                  build InferenceEvent        │   │
            │                            │                 │   │
            │                            ▼                 │   │
            │            transport.emit(event) (non-blocking)  │
            │                            │                 │   │
            │                            ▼                 │   │
            │              asyncio.Queue (bounded, e.g. 1024)  │
            │                            │                 │   │
            │            ┌───────────────┘                 │   │
            │            ▼                                 │   │
            │   background worker task (lifespan-managed)  │   │
            │            │                                 │   │
            │            ▼ httpx.AsyncClient POST          │   │
            │      /ingest router  ──► validate ──►        │   │
            │                          extract  ──►        │   │
            │                          insert into         │   │
            │                          inference_logs ─────┘   │
            └──────────────────────────────────────────────────┘
                                  │
                                  ▼
                          ┌───────────────┐
                          │  Postgres     │
                          │  + inference_ │
                          │    logs       │
                          └───────────────┘
```

Note: the worker POSTs to `localhost`. That's fine in Phase 2 because ingestion is in the same process. In Phase 3 the queue is swapped for `XADD` and the worker becomes a separate container.

---

## Folder structure (delta from Phase 1)

```
ollive/
├── sdk/                                  # NEW — local uv package
│   ├── pyproject.toml
│   └── llm_sdk/
│       ├── __init__.py
│       ├── events.py                     # InferenceEvent, Status, Provider literals
│       ├── instrumented.py               # InstrumentedProvider wrapper
│       ├── transport.py                  # HTTPTransport + AsyncQueueDispatcher
│       └── previews.py                   # safe truncation helpers
│
├── api/
│   ├── pyproject.toml                    # adds sdk as path dep:  ollive-llm-sdk = { path = "../sdk" }
│   └── app/
│       ├── main.py                       # lifespan: start/stop SDK dispatcher
│       ├── providers/
│       │   └── registry.py               # now returns InstrumentedProvider(...)
│       └── routes/
│           └── ingest.py                 # NEW — POST /ingest
│
└── docs/
    └── PHASE_2.md                        # this file
```

---

## Event schema

```python
# sdk/llm_sdk/events.py
from typing import Literal
from datetime import datetime
from uuid import UUID
from pydantic import BaseModel

Status = Literal["success", "error", "cancelled"]

class TokenUsage(BaseModel):
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_tokens: int | None = None

class InferenceEvent(BaseModel):
    event_id: UUID                       # client-side UUID, idempotency key
    conversation_id: UUID
    message_id: UUID                     # the assistant message this call produced
    provider: str
    model: str
    status: Status
    started_at: datetime
    ended_at: datetime
    latency_ms: int                      # ended_at - started_at
    ttft_ms: int | None = None           # time to first token (None on error before first chunk)
    usage: TokenUsage | None = None
    error_type: str | None = None        # exception class name
    error_message: str | None = None     # truncated
    input_preview: str                   # first ~500 chars of final user message
    output_preview: str                  # first ~500 chars of assistant response
    sdk_version: str
```

`event_id` is generated client-side so `/ingest` can be idempotent (upsert on `event_id`).

---

## SDK contract

```python
# sdk/llm_sdk/instrumented.py
class InstrumentedProvider(BaseProvider):
    def __init__(self, inner: BaseProvider, dispatcher: EventDispatcher): ...

    async def stream(self, messages, model, api_key, *, context: CallContext):
        # context carries conversation_id + message_id from the route layer
        started = monotonic_ns()
        first_chunk_at = None
        chunks_out, usage, status, err = [], None, "success", None
        try:
            async for chunk in self.inner.stream(messages, model, api_key):
                if first_chunk_at is None:
                    first_chunk_at = monotonic_ns()
                if chunk.delta:
                    chunks_out.append(chunk.delta)
                if chunk.usage:
                    usage = chunk.usage
                yield chunk
        except asyncio.CancelledError:
            status = "cancelled"
            raise
        except Exception as e:
            status, err = "error", e
            raise
        finally:
            event = build_event(context, started, first_chunk_at, chunks_out, usage, status, err)
            await self.dispatcher.emit(event)   # never raises, never blocks meaningfully
```

`dispatcher.emit` puts the event on a bounded `asyncio.Queue` and returns immediately. If the queue is full → drop + log warning. Chat path is unaffected either way.

---

## Transport (Phase 2 HTTP)

```python
# sdk/llm_sdk/transport.py
class AsyncQueueDispatcher:
    def __init__(self, sink: EventSink, maxsize: int = 1024): ...
    async def start(self): ...      # spawn worker task
    async def stop(self): ...       # drain + cancel
    async def emit(self, event):    # put_nowait → on QueueFull: increment dropped counter, log, return

class HTTPSink(EventSink):
    def __init__(self, base_url: str, timeout: float = 2.0): ...
    async def send(self, event): ...  # httpx POST, swallow all errors
```

Lifespan in `api/app/main.py` starts the dispatcher on app startup, stops it on shutdown (drain with a 5s timeout).

---

## `/ingest` endpoint

| Method | Path | Body | Response |
|---|---|---|---|
| POST | `/ingest` | `InferenceEvent` JSON | `204 No Content` on success / `400` on validation fail |

Behavior:
1. Pydantic validates payload (same model the SDK uses — single source of truth).
2. Extraction step: truncate previews to 500 chars (defense in depth, SDK already does this), normalize null token counts.
3. Upsert into `inference_logs` ON CONFLICT (event_id) DO NOTHING — idempotency.

---

## Schema delta

```sql
create table inference_logs (
  event_id          uuid primary key,
  conversation_id   uuid not null,
  message_id        uuid not null,
  provider          text not null,
  model             text not null,
  status            text not null check (status in ('success','error','cancelled')),
  started_at        timestamptz not null,
  ended_at          timestamptz not null,
  latency_ms        integer not null,
  ttft_ms           integer,
  prompt_tokens     integer,
  completion_tokens integer,
  total_tokens      integer,
  error_type        text,
  error_message     text,
  input_preview     text not null,
  output_preview    text not null,
  sdk_version       text not null,
  created_at        timestamptz not null default now()
);
create index on inference_logs (created_at desc);
create index on inference_logs (conversation_id);
create index on inference_logs (provider, model, started_at desc);
create index on inference_logs (status) where status <> 'success';
```

No FK to `conversations` — keeps logs decoupled, survives conversation deletion (auditable trail), and prepares for Phase 3 where ingestion may run before the worker sees the latest `conversations` state.

---

## Failure-isolation guarantees (the must-nots)

The SDK and ingestion path **must not**:
- Raise into the chat code path.
- Add measurable latency to user-visible streaming.
- Block app shutdown (drain has a hard timeout).
- Cause unbounded memory growth (queue is bounded, oldest-drop or new-drop policy documented).
- Log API keys, full prompts, or full responses (only truncated previews).

Each of these gets a test in Phase 2:
- Kill `/ingest` mid-chat → chat still completes, dropped count increments.
- Make `/ingest` slow (sleep 10s) → chat latency unchanged.
- Queue overflow simulation → emit returns immediately, drop counter increments.

---

## Exit criteria

- [ ] `sdk/` is its own uv package, imported into `api/` via path dep.
- [ ] Every chat turn (success, cancelled, error) produces exactly one row in `inference_logs`.
- [ ] TTFT is non-null on successful streams; `latency_ms` ≥ `ttft_ms`.
- [ ] Killing the ingest route (e.g. raise 500) does not break chat; events get dropped, counter visible in logs.
- [ ] Cancel mid-stream → row with `status='cancelled'`, partial `output_preview`.
- [ ] Provider errors → row with `status='error'`, `error_type` populated.
- [ ] No regression in Phase 1 exit criteria.
- [ ] Route code in `conversations.py` has near-zero diff (instrumentation lives in the registry).
