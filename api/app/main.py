"""
FastAPI application entry point.

Creates the `app` instance, attaches CORS middleware so the React dev server
(localhost:5173) can call the API, and mounts the two routers:
- `/conversations` — chat history and SSE streaming
- `/settings/providers` — API key management
"""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.routes.conversations import router as conversations_router
from app.routes.settings import router as settings_router

app = FastAPI(title="Ollive API", version="0.1.0")

# Allow the React dev server (and any other origins in CORS_ORIGINS) to make
# cross-origin requests.  In production this should be locked to the real domain.
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(conversations_router)
app.include_router(settings_router)


@app.get("/health")
async def health():
    """Liveness probe used by Docker / orchestrators to check the service is up."""
    return {"status": "ok"}
