# Ollive

A multi-provider LLM chat app with streaming responses, an inference logging pipeline, PII redaction, and a metrics dashboard.

## Quick start

```bash
cp .env.example .env
docker compose up --build
```

- Web UI: http://localhost:5173
- API + docs: http://localhost:8000/docs
- Postgres: localhost:5432 (user: `postgres`, db: `ollive`)

First boot takes ~2 min (image pulls + dependency install). Subsequent starts are fast.

## Usage

1. Open http://localhost:5173/settings
2. Paste an API key for Gemini, OpenAI, or Anthropic and click **Save**
3. Click **Test** to verify the key works
4. Go to **Chat**, pick a provider + model, and start chatting
5. Go to **Dashboard** to see latency/throughput/error metrics

## Architecture

```
web (React + Vite)
        │ HTTP / SSE
api (FastAPI) ──── XADD ──→ redis:stream:inference
        │                          │ XREADGROUP
        │                    worker (ingestion)
        │                          │
        └──────────────── db (Postgres)
```

- **Streaming** via SSE — responses token by token; cancel mid-stream
- **SDK** (`sdk/llm_sdk`) wraps every LLM call, emits `InferenceEvent` to Redis Streams
- **Ingestion worker** (`worker/`) reads events, applies PII redaction, writes to `inference_logs`
- **Metrics API** (`GET /metrics/summary`) aggregates p50/p95/p99 latency, TTFT, error rate, throughput
- **PII redaction**: emails, phone numbers, credit cards, SSNs, API keys — stripped before DB write

## Schema decisions

| Decision | Why |
|---|---|
| Redis Streams + consumer groups | At-least-once delivery, backpressure-safe, worker can restart without losing events |
| Dead-letter stream | Unparseable/malformed events don't block the queue |
| XAUTOCLAIM | Reclaims stuck messages if a worker crashes mid-insert |
| asyncio queue in SDK (fire-and-forget) | SDK never adds latency to the chat path |
| PII redaction in worker, not API | API path is latency-sensitive; worker is async and can be slower |
| ON CONFLICT (event_id) DO NOTHING | Idempotent inserts — safe to redeliver |

## What I'd improve

- Encrypt provider keys at rest (Fernet key in env)
- Add authentication / multi-tenancy
- Horizontal worker scaling with Redis consumer group load balancing
- spaCy NER for name/entity redaction (Phase 4 stretch)
- Prometheus/Grafana instead of custom metrics endpoint
- Connection pooling in worker (asyncpg pool)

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
| Stream length | `docker compose exec redis redis-cli XLEN stream:inference` |

## Project structure

```
ollive/
├── docker-compose.yml
├── sdk/                   # llm_sdk Python package (shared by api + worker)
│   └── llm_sdk/
│       ├── events.py      # InferenceEvent schema
│       ├── instrumented.py# InstrumentedProvider wrapper
│       ├── previews.py    # truncate helper
│       └── transport.py   # AsyncQueueDispatcher + EventSink protocol
├── api/                   # FastAPI backend (uv)
│   ├── app/
│   │   ├── main.py
│   │   ├── redis_sink.py  # RedisSink (XADD to stream:inference)
│   │   ├── sdk_setup.py   # dispatcher singleton
│   │   ├── providers/     # Gemini, OpenAI, Anthropic adapters
│   │   └── routes/        # conversations, settings, ingest, metrics
│   └── migrations/        # Alembic (0001 schema, 0002 inference_logs, 0003 PII columns)
├── worker/                # Ingestion worker (asyncpg + redis)
│   └── worker/
│       ├── main.py        # XREADGROUP consumer loop
│       ├── db.py          # asyncpg INSERT
│       ├── redaction.py   # PII regex patterns
│       └── config.py
├── web/                   # React + Vite + Tailwind v4 (pnpm)
│   └── src/
│       ├── pages/         # Chat, Settings, Dashboard
│       └── components/
└── k8s/                   # Kubernetes manifests (kustomize)
    ├── kustomization.yaml
    ├── namespace.yaml
    ├── configmap.yaml
    ├── secret.yaml.example
    ├── postgres-statefulset.yaml
    ├── redis-deployment.yaml
    ├── api-deployment.yaml
    ├── worker-deployment.yaml
    ├── web-deployment.yaml
    └── ingress.yaml
```

## Kubernetes deployment

```bash
# 1. Build and push images (replace registry/tag as needed)
docker build -t your-registry/ollive-api:latest -f api/Dockerfile .
docker build -t your-registry/ollive-worker:latest -f worker/Dockerfile .
docker build -t your-registry/ollive-web:latest web/

# 2. Copy and fill in the secret
cp k8s/secret.yaml.example k8s/secret.yaml
# edit k8s/secret.yaml with real base64-encoded values

# 3. Update image references in k8s/*.yaml to match your registry

# 4. Apply
kubectl apply -k k8s/
```

## Phases

- **Phase 1**: Multi-provider chatbot with streaming, cancel, provider key management
- **Phase 2**: In-process logging SDK — `InferenceEvent` emitted fire-and-forget
- **Phase 3**: Redis Streams ingestion pipeline — SDK → XADD, worker → XREADGROUP
- **Phase 4**: PII redaction in worker (email, phone, credit card, SSN, API keys)
- **Phase 5**: Metrics dashboard — p50/p95/p99 latency, TTFT, throughput, error breakdown, time series
- **Phase 6**: Kubernetes manifests, architecture docs
