"""
Alembic async migration environment.

This file is executed by Alembic when running `alembic upgrade head` (or any
other migration command).  The async setup is required because the app uses
an asyncpg driver — Alembic's default sync engine cannot connect to it.

Key responsibilities:
- Read DATABASE_URL from the environment (Docker injects it; falls back to
  the value in alembic.ini for local runs).
- Import all ORM models so `Base.metadata` is fully populated before Alembic
  compares it against the live schema for autogenerate.
- Run migrations with `NullPool` so the temporary engine doesn't keep idle
  connections open after the migration command exits.
"""

import asyncio
import os
from logging.config import fileConfig

from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

from alembic import context

from app.db.engine import Base
import app.db.models  # noqa: F401 — registers all ORM models on Base.metadata

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# Alembic uses this to diff the current schema against the models.
target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """Run migrations without an active DB connection (generates SQL only).

    Useful for generating a migration script to review before applying.
    """
    url = os.environ.get("DATABASE_URL", config.get_main_option("sqlalchemy.url"))
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    """Execute the pending migrations on an open synchronous connection.

    Called by `run_async_migrations` via `run_sync` to bridge the async/sync
    boundary that Alembic's internals require.
    """
    context.configure(connection=connection, target_metadata=target_metadata)
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    """Create a short-lived async engine, run migrations, and dispose it."""
    cfg = config.get_section(config.config_ini_section, {})
    # Prefer the environment variable so Docker Compose can override alembic.ini.
    cfg["sqlalchemy.url"] = os.environ.get("DATABASE_URL", cfg.get("sqlalchemy.url", ""))
    connectable = async_engine_from_config(
        cfg,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,  # no pooling — this engine is used once then disposed
    )
    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)
    await connectable.dispose()


def run_migrations_online() -> None:
    """Entry point for online migrations (the normal `alembic upgrade head` path)."""
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
