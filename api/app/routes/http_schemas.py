"""
Pydantic HTTP schemas — request bodies and response models for the REST API.

These define the data shapes that cross the HTTP boundary.  They are kept
separate from the ORM models (`app/db/models.py`) so the DB schema can evolve
independently of the public API contract.

`model_config = {"from_attributes": True}` lets Pydantic construct a response
object directly from a SQLAlchemy ORM instance (reads object attributes instead
of dict keys), so routes can return ORM objects and FastAPI will serialise them
through the response model automatically.
"""

import uuid
from datetime import datetime

from pydantic import BaseModel


# ---------------------------------------------------------------------------
# Conversations
# ---------------------------------------------------------------------------


class ConversationCreate(BaseModel):
    """Request body for POST /conversations — start a new chat session."""

    provider: str
    model: str
    title: str | None = None


class ConversationResponse(BaseModel):
    """Single conversation row returned by list / create / get endpoints."""

    id: uuid.UUID
    title: str | None
    provider: str
    model: str
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class MessageResponse(BaseModel):
    """A single message turn (user prompt or assistant reply)."""

    id: uuid.UUID
    conversation_id: uuid.UUID
    role: str
    content: str
    created_at: datetime

    model_config = {"from_attributes": True}


class ConversationWithMessages(ConversationResponse):
    """Conversation detail response that includes the full message history."""

    messages: list[MessageResponse] = []


class MessageCreate(BaseModel):
    """Request body for POST /conversations/{id}/messages — send a user message."""

    content: str


# ---------------------------------------------------------------------------
# Provider keys
# ---------------------------------------------------------------------------


class ProviderKeyUpsert(BaseModel):
    """Request body for PUT /settings/providers/{provider} — save or replace a key."""

    api_key: str


class ProviderKeyResponse(BaseModel):
    """Provider key row returned by list / upsert endpoints.

    The raw `api_key` is never included in responses.  Only `key_hint`
    (last four characters, e.g. `...abcd`) is exposed so the UI can confirm
    which key is saved without leaking the secret.
    """

    provider: str
    key_hint: str
    is_active: bool
    created_at: datetime
    updated_at: datetime
    last_used_at: datetime | None

    model_config = {"from_attributes": True}
