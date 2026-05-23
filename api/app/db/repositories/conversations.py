"""
Data-access functions for conversations and messages.

All functions accept an open `AsyncSession` and return raw ORM objects.
Callers (use-cases) are responsible for committing or rolling back the
session after a sequence of calls.
"""

import uuid
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Conversation, Message


async def list_conversations(db: AsyncSession) -> list[Conversation]:
    """Return all conversations ordered by most-recently-updated first."""
    result = await db.execute(
        select(Conversation).order_by(Conversation.updated_at.desc())
    )
    return list(result.scalars().all())


async def get_conversation(
    db: AsyncSession, conversation_id: uuid.UUID
) -> Conversation | None:
    """Fetch a single conversation by primary key, or None if not found."""
    result = await db.execute(
        select(Conversation).where(Conversation.id == conversation_id)
    )
    return result.scalar_one_or_none()


async def create_conversation(
    db: AsyncSession,
    provider: str,
    model: str,
    title: str | None = None,
) -> Conversation:
    """Insert a new conversation row and return the persisted object."""
    conv = Conversation(provider=provider, model=model, title=title)
    db.add(conv)
    await db.flush()       # assigns the PK without committing the transaction
    await db.refresh(conv) # reload so generated columns (created_at, etc.) are populated
    return conv


async def delete_conversation(
    db: AsyncSession, conversation_id: uuid.UUID
) -> bool:
    """Delete a conversation and its messages (cascaded by FK).

    Returns True if the row existed and was deleted, False if not found.
    """
    conv = await get_conversation(db, conversation_id)
    if not conv:
        return False
    await db.delete(conv)
    return True


async def get_messages(
    db: AsyncSession, conversation_id: uuid.UUID
) -> list[Message]:
    """Return all messages for a conversation, oldest first."""
    result = await db.execute(
        select(Message)
        .where(Message.conversation_id == conversation_id)
        .order_by(Message.created_at)
    )
    return list(result.scalars().all())


async def create_message(
    db: AsyncSession,
    conversation_id: uuid.UUID,
    role: str,
    content: str,
) -> Message:
    """Insert a new message and return the persisted object.

    For assistant messages, content is initially empty string and is
    filled in by `update_message_content` once streaming completes.
    """
    msg = Message(conversation_id=conversation_id, role=role, content=content)
    db.add(msg)
    await db.flush()
    await db.refresh(msg)
    return msg


async def update_message_content(
    db: AsyncSession, message_id: uuid.UUID, content: str
) -> None:
    """Overwrite the content of an existing message.

    Used after SSE streaming ends to persist the full assembled response
    that was accumulated token-by-token in memory.
    """
    result = await db.execute(select(Message).where(Message.id == message_id))
    msg = result.scalar_one_or_none()
    if msg:
        msg.content = content


async def touch_conversation(
    db: AsyncSession, conversation_id: uuid.UUID
) -> None:
    """Bump updated_at to now so the conversation rises to the top of the list."""
    result = await db.execute(
        select(Conversation).where(Conversation.id == conversation_id)
    )
    conv = result.scalar_one_or_none()
    if conv:
        conv.updated_at = datetime.now(timezone.utc)
