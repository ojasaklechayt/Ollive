"""
Data-access functions for provider API keys.

One row exists per provider name (gemini / openai / anthropic).
Upsert logic lives here so callers don't need to know whether a row
already exists.
"""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import ProviderKey


async def list_provider_keys(db: AsyncSession) -> list[ProviderKey]:
    """Return all stored provider keys, ordered alphabetically by provider name."""
    result = await db.execute(select(ProviderKey).order_by(ProviderKey.provider))
    return list(result.scalars().all())


async def get_provider_key(db: AsyncSession, provider: str) -> ProviderKey | None:
    """Fetch the key row for a provider, or None if it has never been configured."""
    result = await db.execute(
        select(ProviderKey).where(ProviderKey.provider == provider)
    )
    return result.scalar_one_or_none()


async def get_active_provider_key(db: AsyncSession, provider: str) -> ProviderKey | None:
    """Fetch the key row only if it is currently marked active.

    Used before each LLM call to ensure we have a usable key.  A key can be
    deactivated without being deleted so the hint remains visible in the UI.
    """
    result = await db.execute(
        select(ProviderKey).where(
            ProviderKey.provider == provider,
            ProviderKey.is_active == True,
        )
    )
    return result.scalar_one_or_none()


async def upsert_provider_key(
    db: AsyncSession, provider: str, api_key: str, key_hint: str
) -> ProviderKey:
    """Insert a new key row or update the existing one for this provider.

    Re-activates the key if it was previously deactivated and a new key is
    submitted.  Returns the persisted row in both cases.
    """
    existing = await get_provider_key(db, provider)
    if existing:
        existing.api_key = api_key
        existing.key_hint = key_hint
        existing.is_active = True
        await db.flush()
        await db.refresh(existing)
        return existing
    pk = ProviderKey(provider=provider, api_key=api_key, key_hint=key_hint)
    db.add(pk)
    await db.flush()
    await db.refresh(pk)
    return pk


async def delete_provider_key(db: AsyncSession, provider: str) -> bool:
    """Delete the key row for a provider.

    Returns True if the row existed and was deleted, False if not found.
    """
    pk = await get_provider_key(db, provider)
    if not pk:
        return False
    await db.delete(pk)
    return True
