# Phase 1 — Chatbot Core

**Goal:** A working multi-provider chatbot with streaming responses and a settings-driven key store. No logging SDK yet. Everything runs via `docker compose up`.

## Toolchain

- **Backend**: Python 3.12, FastAPI, **uv** for dependency management (replaces pip + venv + requirements.txt)
- **Frontend**: React 18 + TypeScript, **Vite 5**, **pnpm** for package management, **Tailwind CSS v4** (CSS-first config via `@tailwindcss/vite`)
- **DB**: Postgres 16
- **Container runtime**: Docker + Docker Compose v2

## Pre-implementation research (do this before writing code)

Before starting Phase 1, fetch the latest official docs for the moving parts below — versions and best practices change fast and stale memory will produce broken code. Save key snippets/URLs into `docs/research/` for reference.

| Topic | Why | Where to look |
|---|---|---|
| `uv` in Docker | Correct multi-stage pattern, cache mounts, `uv sync --frozen` flow | `docs.astral.sh/uv/guides/integration/docker/` |
| `pnpm` in Docker | corepack vs install, store mount, lockfile handling | `pnpm.io/docker` |
| **Tailwind v4** setup | v4 dropped `tailwind.config.js` + `postcss.config.js` in favor of `@import "tailwindcss"` + `@tailwindcss/vite` plugin — **very different from v3** | `tailwindcss.com/docs/installation/using-vite` |
| Vite 5 + React + TS template | Current scaffold via `pnpm create vite` | `vitejs.dev/guide/` |
| FastAPI SSE streaming | `sse-starlette` `EventSourceResponse` patterns + cancellation | `github.com/sysid/sse-starlette` |
| Gemini streaming SDK | `google-genai` (the new SDK, not `google-generativeai`) — streaming + usage metadata | `googleapis.github.io/python-genai/` |
| OpenAI streaming | `openai` Python SDK v1 streaming + `stream_options={"include_usage": True}` | `platform.openai.com/docs/api-reference/streaming` |
| Anthropic streaming | `anthropic` Python SDK `messages.stream()` + final usage event | `docs.anthropic.com/en/api/messages-streaming` |
| SQLAlchemy 2.0 async | Current async session patterns with FastAPI | `docs.sqlalchemy.org/en/20/orm/extensions/asyncio.html` |
| Alembic + async | `env.py` async template, autogenerate with async engine | `alembic.sqlalchemy.org/en/latest/cookbook.html` |

**Rule of thumb:** if memory says a library works a certain way, verify against current docs before committing the pattern. Especially Tailwind v4 — it's a meaningful break from v3.

---

## Scope

### In scope
- Multi-provider chat (Gemini, OpenAI, Anthropic)
- Provider API keys stored in Postgres (plaintext for demo, documented as known limitation)
- Settings page to add/update/delete/test provider keys
- Multi-turn conversations with persistent history
- SSE token streaming
- Cancel an in-flight response
- List + resume conversations
- One-command Docker startup

### Out of scope (later phases)
- Logging SDK + ingestion pipeline (Phase 2–3)
- PII redaction (Phase 4)
- Metrics dashboard (Phase 5)
- Auth — single-user demo only
- Encryption at rest for keys

---

## Architecture

```
┌──────────────────────┐         ┌─────────────────────────┐
│  React + Vite (web)  │         │  FastAPI (api)          │
│  ─ /settings         │ ──────► │  /settings/providers    │
│    add / test keys   │         │                         │
│  ─ /chat             │  SSE    │  /conversations/...     │
│    streaming chat    │ ──────► │    /messages   (SSE)    │
│    cancel button     │ ◄────── │    /cancel              │
│  ─ provider picker   │         │                         │
│    only shows        │         │  ProviderRegistry       │
│    configured ones   │         │   ├─ GeminiProvider     │
└──────────────────────┘         │   ├─ OpenAIProvider     │
                                 │   └─ AnthropicProvider  │
                                 └──────────┬──────────────┘
                                            │ asyncpg
                                            ▼
                                 ┌─────────────────────────┐
                                 │  Postgres (db)          │
                                 │   conversations         │
                                 │   messages              │
                                 │   provider_keys         │
                                 └─────────────────────────┘
```

Three containers, one network, single `docker compose up`.

---

## Folder structure

```
ollive/
├── docker-compose.yml
├── .env.example                  # APP env defaults, copied to .env on first run
├── .gitignore
├── README.md
├── PLAN.md                       # multi-phase roadmap
├── docs/
│   └── PHASE_1.md                # this file
│
├── api/                          # FastAPI backend (uv-managed)
│   ├── Dockerfile
│   ├── pyproject.toml            # project metadata + deps (replaces requirements.txt)
│   ├── uv.lock                   # locked deps, committed
│   ├── .python-version           # 3.12
│   ├── alembic.ini
│   ├── migrations/               # Alembic revision files
│   │   └── versions/
│   └── app/
│       ├── __init__.py
│       ├── main.py               # FastAPI app, CORS, router mounting
│       ├── config.py             # pydantic-settings env loader
│       ├── db.py                 # async engine, session factory
│       ├── models.py             # SQLAlchemy ORM models
│       ├── schemas.py            # Pydantic request/response models
│       ├── deps.py               # FastAPI dependencies (db session, etc.)
│       ├── streaming.py          # SSE helpers + active-stream registry
│       ├── routes/
│       │   ├── __init__.py
│       │   ├── conversations.py  # CRUD + /messages SSE + /cancel
│       │   └── settings.py       # provider key CRUD + /test
│       └── providers/
│           ├── __init__.py
│           ├── base.py           # BaseProvider, StreamChunk, TokenUsage
│           ├── registry.py       # resolves provider name -> instance
│           ├── gemini.py
│           ├── openai.py
│           └── anthropic.py
│
└── web/                          # React + Vite + Tailwind v4 (pnpm-managed)
    ├── Dockerfile
    ├── package.json
    ├── pnpm-lock.yaml             # committed
    ├── .npmrc                     # node-linker=hoisted for Docker bind-mount friendliness
    ├── vite.config.ts             # registers @tailwindcss/vite plugin
    ├── tsconfig.json
    ├── tsconfig.node.json
    ├── index.html
    └── src/
        ├── main.tsx
        ├── App.tsx
        ├── api.ts                 # fetch wrappers
        ├── types.ts
        ├── index.css              # `@import "tailwindcss";` + any @theme overrides
        ├── pages/
        │   ├── Chat.tsx
        │   └── Settings.tsx
        └── components/
            ├── ConversationList.tsx
            ├── MessageList.tsx
            ├── Composer.tsx
            └── ProviderPicker.tsx
```

---

## API surface

### Settings
| Method | Path | Purpose |
|---|---|---|
| GET | `/settings/providers` | List configured providers; returns masked key hint (`...abcd`) |
| PUT | `/settings/providers/{provider}` | Upsert key for provider (`gemini` / `openai` / `anthropic`) |
| DELETE | `/settings/providers/{provider}` | Remove key |
| POST | `/settings/providers/{provider}/test` | Tiny call to verify the key works |

### Conversations
| Method | Path | Purpose |
|---|---|---|
| GET | `/conversations` | List (id, title, provider, model, updated_at) |
| POST | `/conversations` | Create (body: provider, model, optional title) |
| GET | `/conversations/{id}` | Fetch with full message history |
| DELETE | `/conversations/{id}` | Delete |
| POST | `/conversations/{id}/messages` | **SSE stream**: send user message, stream assistant reply |
| POST | `/conversations/{id}/cancel` | Cancel the in-flight stream for this conversation |

### SSE event shape
```
event: chunk
data: {"delta": "Hello", "message_id": "uuid"}

event: done
data: {"message_id": "uuid", "finish_reason": "stop"}

event: error
data: {"error": "..."}
```

---

## Database schema (Phase 1)

```sql
create table conversations (
  id         uuid primary key default gen_random_uuid(),
  title      text,
  provider   text not null,
  model      text not null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table messages (
  id              uuid primary key default gen_random_uuid(),
  conversation_id uuid not null references conversations(id) on delete cascade,
  role            text not null check (role in ('user','assistant','system')),
  content         text not null,
  created_at      timestamptz not null default now()
);
create index on messages (conversation_id, created_at);

create table provider_keys (
  provider     text primary key,         -- one row per provider
  api_key      text not null,            -- plaintext (demo)
  key_hint     text not null,            -- last 4 chars for UI
  is_active    boolean not null default true,
  created_at   timestamptz not null default now(),
  updated_at   timestamptz not null default now(),
  last_used_at timestamptz
);
```

---

## Provider abstraction

```python
class StreamChunk(BaseModel):
    delta: str
    finish_reason: str | None = None
    usage: TokenUsage | None = None  # populated on final chunk

class TokenUsage(BaseModel):
    prompt_tokens: int
    completion_tokens: int

class BaseProvider(ABC):
    name: str
    @abstractmethod
    async def stream(
        self, messages: list[Message], model: str, api_key: str
    ) -> AsyncIterator[StreamChunk]: ...
    @abstractmethod
    async def test(self, api_key: str) -> bool: ...
```

---

## Cancellation flow

1. Server stores `active_streams: dict[conversation_id, asyncio.Task]`.
2. On new message, register the task.
3. `/cancel` looks up the task → `task.cancel()`.
4. SSE generator catches `asyncio.CancelledError` in `finally`, writes the partial assistant message to DB, closes the stream.

---

## Docker layout

Three containers, one shared network, one named volume for Postgres data. Nothing installed on host — Python and Node only exist inside containers. `docker compose up` is the only command needed.

### Containers
- **db**: `postgres:16-alpine`, healthcheck via `pg_isready`, port `5432`, volume `db_data`.
- **api**: built from `api/Dockerfile` — base `ghcr.io/astral-sh/uv:python3.12-bookworm-slim`. `uv sync --frozen` installs deps from `uv.lock`. Runs `uv run uvicorn` with `--reload`. Bind-mounts `./api` for hot reload. Waits for `db` healthy. Runs `uv run alembic upgrade head` on startup before serving. Port `8000`.
- **web**: built from `web/Dockerfile` — `node:20-alpine` + corepack-enabled `pnpm`. `pnpm install --frozen-lockfile` from `pnpm-lock.yaml`. Runs Vite dev server on `0.0.0.0:5173`. Bind-mounts `./web` with an anonymous volume on `/app/node_modules` to preserve container deps. Tailwind v4 compiles via the `@tailwindcss/vite` plugin — no separate build step. Port `5173`.

### Endpoints after `docker compose up`
- Web UI: `http://localhost:5173`
- API: `http://localhost:8000` (docs at `/docs`)
- Postgres: `localhost:5432` (user/pass/db all `ollive`)

### Required files

**`docker-compose.yml`** (root)
```yaml
services:
  db:
    image: postgres:16-alpine
    restart: unless-stopped
    environment:
      POSTGRES_USER: ollive
      POSTGRES_PASSWORD: ollive
      POSTGRES_DB: ollive
    ports: ["5432:5432"]
    volumes: [db_data:/var/lib/postgresql/data]
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U ollive -d ollive"]
      interval: 3s
      timeout: 3s
      retries: 20

  api:
    build: ./api
    restart: unless-stopped
    environment:
      DATABASE_URL: postgresql+asyncpg://ollive:ollive@db:5432/ollive
      CORS_ORIGINS: http://localhost:5173
    depends_on:
      db: { condition: service_healthy }
    ports: ["8000:8000"]
    volumes:
      - ./api:/app
      - api_venv:/app/.venv     # keep container's uv-managed venv off the host bind-mount
    command: sh -c "uv run alembic upgrade head && uv run uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload"

  web:
    build: ./web
    restart: unless-stopped
    environment:
      VITE_API_URL: http://localhost:8000
    depends_on: [api]
    ports: ["5173:5173"]
    volumes:
      - ./web:/app
      - web_node_modules:/app/node_modules
    command: pnpm dev --host 0.0.0.0

volumes:
  db_data:
  api_venv:
  web_node_modules:
```

**`api/Dockerfile`** (uv-based)
```dockerfile
FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1
# Install deps first for layer caching
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-install-project
COPY . .
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen
EXPOSE 8000
CMD ["uv", "run", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
```

**`api/pyproject.toml`** (Phase 1 deps — managed by `uv add`)
```toml
[project]
name = "ollive-api"
version = "0.1.0"
requires-python = ">=3.12"
dependencies = [
    "fastapi>=0.115",
    "uvicorn[standard]>=0.32",
    "sqlalchemy[asyncio]>=2.0",
    "asyncpg>=0.30",
    "alembic>=1.13",
    "pydantic>=2.9",
    "pydantic-settings>=2.6",
    "sse-starlette>=2.1",
    "httpx>=0.27",
    "google-genai>=0.3",
    "openai>=1.54",
    "anthropic>=0.39",
]
```

**`web/Dockerfile`** (pnpm-based)
```dockerfile
FROM node:20-alpine
RUN corepack enable && corepack prepare pnpm@latest --activate
WORKDIR /app
COPY package.json pnpm-lock.yaml ./
RUN --mount=type=cache,id=pnpm,target=/root/.local/share/pnpm/store \
    pnpm install --frozen-lockfile
COPY . .
EXPOSE 5173
CMD ["pnpm", "dev", "--host", "0.0.0.0"]
```

**`web/package.json`** (key bits)
```json
{
  "scripts": {
    "dev": "vite",
    "build": "tsc -b && vite build",
    "preview": "vite preview"
  },
  "dependencies": {
    "react": "^18.3.1",
    "react-dom": "^18.3.1",
    "react-router-dom": "^6.27.0"
  },
  "devDependencies": {
    "@tailwindcss/vite": "^4.0.0",
    "@types/react": "^18.3.12",
    "@types/react-dom": "^18.3.1",
    "@vitejs/plugin-react": "^4.3.3",
    "tailwindcss": "^4.0.0",
    "typescript": "^5.6.3",
    "vite": "^5.4.10"
  },
  "packageManager": "pnpm@9.12.0"
}
```

**`web/vite.config.ts`**
```ts
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: { host: true, port: 5173 },
});
```

**`web/src/index.css`** (Tailwind v4 — no config file needed)
```css
@import "tailwindcss";

/* Optional theme overrides */
@theme {
  --font-sans: "Inter", system-ui, sans-serif;
}
```

**`.env.example`** (root — copied to `.env` on first run; compose reads it)
```
# Postgres
POSTGRES_USER=ollive
POSTGRES_PASSWORD=ollive
POSTGRES_DB=ollive

# API
DATABASE_URL=postgresql+asyncpg://ollive:ollive@db:5432/ollive
CORS_ORIGINS=http://localhost:5173

# Web
VITE_API_URL=http://localhost:8000
```

**`.gitignore`** (root)
```
.env
__pycache__/
*.pyc
.venv/
node_modules/
dist/
.vite/
.DS_Store
```

### One-command run
```bash
docker compose up --build
```
First boot: ~2 min (image pulls + pip install + npm install). Subsequent boots: seconds.

### Common ops
| Action | Command |
|---|---|
| Stop everything | `docker compose down` |
| Stop + wipe DB | `docker compose down -v` |
| Rebuild after dep change | `docker compose up --build` |
| Tail api logs | `docker compose logs -f api` |
| Shell into api | `docker compose exec api bash` |
| Add a Python dep | `docker compose exec api uv add <pkg>` |
| Run a migration | `docker compose exec api uv run alembic upgrade head` |
| New migration | `docker compose exec api uv run alembic revision --autogenerate -m "msg"` |
| Add a JS dep | `docker compose exec web pnpm add <pkg>` |
| psql into db | `docker compose exec db psql -U ollive` |

---

## Exit criteria

- [ ] `docker compose up` starts all three containers cleanly on a fresh checkout
- [ ] Settings page: add a Gemini key → test → see green check
- [ ] Add an OpenAI or Anthropic key (BYO)
- [ ] Create a conversation, pick a provider, send a message → response streams token-by-token
- [ ] Cancel mid-stream → partial response saved, stream ends
- [ ] Reload page → conversation list persists, click to resume with full history
- [ ] Delete a key → provider disappears from picker
- [ ] Restart containers → all data persists (volume mounted)
