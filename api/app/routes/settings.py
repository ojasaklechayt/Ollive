"""
HTTP routes for provider API key management.

Thin handlers that delegate to the settings use-case layer.  The Settings
page in the frontend calls these endpoints to add, update, test, and remove
LLM provider keys.
"""

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.deps import get_db
from app.routes.http_schemas import ProviderKeyResponse, ProviderKeyUpsert
from app.usecases import settings as uc

router = APIRouter(prefix="/settings/providers", tags=["settings"])


@router.get("", response_model=list[ProviderKeyResponse])
async def list_providers(db: AsyncSession = Depends(get_db)):
    """List all configured provider keys (masked — raw key is never returned)."""
    return await uc.list_providers(db)


@router.put("/{provider}", response_model=ProviderKeyResponse)
async def upsert_provider(
    provider: str, body: ProviderKeyUpsert, db: AsyncSession = Depends(get_db)
):
    """Save or replace the API key for a provider (gemini / openai / anthropic)."""
    return await uc.upsert_provider(db, provider, body)


@router.delete("/{provider}", status_code=204)
async def delete_provider(provider: str, db: AsyncSession = Depends(get_db)):
    """Remove the stored API key for a provider."""
    await uc.delete_provider(db, provider)


@router.post("/{provider}/test")
async def test_provider(provider: str, db: AsyncSession = Depends(get_db)):
    """Make a small test call to confirm the stored key is valid."""
    await uc.test_provider(db, provider)
    return {"ok": True}
