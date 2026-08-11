from contextlib import asynccontextmanager

import redis.asyncio as aioredis
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.routes.conversations import router as conversations_router
from app.routes.ingest import router as ingest_router
from app.routes.metrics import router as metrics_router
from app.routes.settings import router as settings_router
from app.sdk_setup import dispatcher


@asynccontextmanager
async def lifespan(app: FastAPI):
    await dispatcher.start()
    app.state.redis = aioredis.from_url(settings.redis_url, decode_responses=False)
    yield
    await dispatcher.stop()
    await app.state.redis.aclose()


app = FastAPI(title="Ollive API", version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(conversations_router)
app.include_router(settings_router)
app.include_router(ingest_router)
app.include_router(metrics_router)


@app.get("/health")
async def health():
    return {"status": "ok"}
