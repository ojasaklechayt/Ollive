"""
Settings use-cases — business logic for provider API key management.

Validates provider names and key values, delegates all DB reads/writes to
the providers repository, and delegates connectivity tests to the provider
adapters.  HTTP error responses (404, 400, 422) are raised here rather than
in the route layer so they can be tested without an HTTP context if needed.
"""

from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.repositories import providers as prov_repo
from app.providers.registry import get_provider
from app.routes.http_schemas import ProviderKeyResponse, ProviderKeyUpsert

# The set of provider names the app recognises.  Must match the keys in
# `app/providers/registry.py`.
VALID_PROVIDERS = {"gemini", "openai", "anthropic"}


async def list_providers(db: AsyncSession) -> list[ProviderKeyResponse]:
    """Return all configured provider keys (masked — raw key never returned)."""
    keys = await prov_repo.list_provider_keys(db)
    return [ProviderKeyResponse.model_validate(k) for k in keys]


async def upsert_provider(
    db: AsyncSession, provider: str, body: ProviderKeyUpsert
) -> ProviderKeyResponse:
    """Save or replace the API key for a provider.

    Validates:
    - `provider` is one of the known provider names.
    - `api_key` is non-empty after stripping whitespace.

    Raises 400 for unknown providers, 422 for empty keys.
    """
    if provider not in VALID_PROVIDERS:
        raise HTTPException(status_code=400, detail=f"Unknown provider: {provider}")

    key = body.api_key.strip()
    if not key:
        raise HTTPException(status_code=422, detail="api_key must not be empty")

    # Show only the last 4 chars in the UI to confirm which key is stored.
    hint = f"...{key[-4:]}" if len(key) >= 4 else "...****"
    pk = await prov_repo.upsert_provider_key(db, provider, key, hint)
    return ProviderKeyResponse.model_validate(pk)


async def delete_provider(db: AsyncSession, provider: str) -> None:
    """Remove the API key for a provider.

    Raises 404 if no key exists for this provider.
    """
    deleted = await prov_repo.delete_provider_key(db, provider)
    if not deleted:
        raise HTTPException(status_code=404, detail="Provider key not found")


async def test_provider(db: AsyncSession, provider: str) -> None:
    """Make a minimal API call to verify the stored key works.

    Raises 404 if no active key is found, 400 if the test call fails.
    """
    pk = await prov_repo.get_active_provider_key(db, provider)
    if not pk:
        raise HTTPException(status_code=404, detail="No active key for this provider")

    prov = get_provider(provider)
    ok = await prov.test(pk.api_key)
    if not ok:
        raise HTTPException(
            status_code=400, detail="Key test failed — check the key and try again"
        )
