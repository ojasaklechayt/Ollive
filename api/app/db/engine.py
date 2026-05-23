"""
Async SQLAlchemy engine and session factory.

A single engine is created at import time from the DATABASE_URL env var.
`AsyncSessionLocal` is the session factory used by the FastAPI dependency
in `deps.py`.  `Base` is the declarative base that all ORM models inherit
from — Alembic reads `Base.metadata` to generate migrations.
"""

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from app.config import settings

# One engine per process; asyncpg handles the connection pool internally.
engine = create_async_engine(settings.database_url, echo=False)

# expire_on_commit=False keeps ORM objects usable after a commit without
# triggering lazy loads (important for async — lazy loads raise errors).
AsyncSessionLocal = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


class Base(DeclarativeBase):
    """Shared declarative base for all ORM models."""
