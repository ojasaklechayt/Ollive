"""
FastAPI dependency that provides a database session per request.

Import `get_db` with `Depends(get_db)` in any route that needs DB access.
The session is committed on success and rolled back on any unhandled exception,
then closed when the request finishes.
"""

from collections.abc import AsyncGenerator

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.engine import AsyncSessionLocal


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """Yield an async SQLAlchemy session for the lifetime of one HTTP request.

    Opens a new session from the pool, yields it to the route handler, then:
    - commits if the handler returns normally
    - rolls back if any exception propagates out of the handler
    The session is always returned to the pool when the block exits.
    """
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
