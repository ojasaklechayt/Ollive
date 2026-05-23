# Ollive

A multi-provider LLM chat app with streaming responses, built as a foundation for an inference logging and observability platform.

## Quick start

```bash
cp .env.example .env
docker compose up --build
```

- Web UI: http://localhost:5173
- API + docs: http://localhost:8000/docs
- Postgres: localhost:5432 (user/pass/db: `ollive`)

First boot takes ~2 min (image pulls + dependency install). Subsequent starts are fast.

## Usage

1. Open http://localhost:5173/settings
2. Paste an API key for Gemini, OpenAI, or Anthropic and click **Save**
3. Click **Test** to verify the key works
4. Go to **Chat**, click **New chat**, pick your provider + model, and start chatting

## Architecture

Three containers, one network:

```
web (React + Vite)  →  api (FastAPI)  →  db (Postgres)
```

- Streaming via SSE — responses token by token
- Cancel mid-stream with the **Stop** button
- Conversation history persisted to Postgres
- Provider keys stored in Postgres (plaintext — demo only)

## Common commands

| Action | Command |
|---|---|
| Stop everything | `docker compose down` |
| Stop + wipe DB | `docker compose down -v` |
| Rebuild after dep change | `docker compose up --build` |
| Tail API logs | `docker compose logs -f api` |
| Shell into API | `docker compose exec api bash` |
| Add Python dep | `docker compose exec api uv add <pkg>` |
| Run migration | `docker compose exec api uv run alembic upgrade head` |
| New migration | `docker compose exec api uv run alembic revision --autogenerate -m "msg"` |
| Add JS dep | `docker compose exec web pnpm add <pkg>` |
| psql | `docker compose exec db psql -U ollive` |

## Project structure

```
ollive/
├── docker-compose.yml
├── api/                  # FastAPI backend (uv)
│   ├── app/
│   │   ├── main.py
│   │   ├── providers/    # Gemini, OpenAI, Anthropic adapters
│   │   └── routes/       # conversations, settings
│   └── migrations/       # Alembic
└── web/                  # React + Vite + Tailwind v4 (pnpm)
    └── src/
        ├── pages/        # Chat, Settings
        └── components/
```

## Phases

- **Phase 1** (current): Multi-provider chatbot with streaming
- **Phase 2**: In-process logging SDK
- **Phase 3**: Redis Streams ingestion pipeline
- **Phase 4**: PII redaction in ingestion worker
- **Phase 5**: Metrics dashboard
