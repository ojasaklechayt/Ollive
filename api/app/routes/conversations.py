"""
HTTP routes for conversation management and SSE streaming.

This layer is intentionally thin — each handler validates the incoming
request (FastAPI does this automatically via the schema types), delegates
all logic to the use-case layer, and returns the result.

The SSE endpoint wraps the async generator returned by the use-case in an
`EventSourceResponse` so sse-starlette handles chunked transfer encoding,
keep-alive pings, and client-disconnect detection.
"""

import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sse_starlette.sse import EventSourceResponse

from app.db.deps import get_db
from app.routes.http_schemas import (
    ConversationCreate,
    ConversationResponse,
    ConversationWithMessages,
    MessageCreate,
)
from app.usecases import conversations as uc

router = APIRouter(prefix="/conversations", tags=["conversations"])


@router.get("", response_model=list[ConversationResponse])
async def list_conversations(db: AsyncSession = Depends(get_db)):
    """List all conversations, most-recently-updated first."""
    return await uc.list_conversations(db)


@router.post("", response_model=ConversationResponse, status_code=201)
async def create_conversation(body: ConversationCreate, db: AsyncSession = Depends(get_db)):
    """Start a new conversation with a given provider and model."""
    return await uc.create_conversation(db, body)


@router.get("/{conversation_id}", response_model=ConversationWithMessages)
async def get_conversation(
    conversation_id: uuid.UUID, db: AsyncSession = Depends(get_db)
):
    """Fetch a conversation and its complete message history."""
    return await uc.get_conversation(db, conversation_id)


@router.delete("/{conversation_id}", status_code=204)
async def delete_conversation(
    conversation_id: uuid.UUID, db: AsyncSession = Depends(get_db)
):
    """Delete a conversation and all its messages."""
    await uc.delete_conversation(db, conversation_id)


@router.post("/{conversation_id}/messages")
async def send_message(
    conversation_id: uuid.UUID,
    body: MessageCreate,
    db: AsyncSession = Depends(get_db),
):
    """Send a user message and stream the assistant reply as SSE.

    The response is a text/event-stream with three event types:
    - `chunk` — carries a text delta and the assistant message_id
    - `done`  — signals the stream ended (includes finish_reason)
    - `error` — signals an unexpected provider error
    """
    generator = await uc.stream_message(db, conversation_id, body.content)
    return EventSourceResponse(generator)


@router.post("/{conversation_id}/cancel")
async def cancel_conversation_stream(conversation_id: uuid.UUID):
    """Signal the active SSE stream for this conversation to stop.

    The generator will finish its current chunk, emit a `done` event with
    `finish_reason: cancelled`, and persist whatever was streamed so far.
    """
    cancelled = uc.cancel_stream(conversation_id)
    return {"cancelled": cancelled}
