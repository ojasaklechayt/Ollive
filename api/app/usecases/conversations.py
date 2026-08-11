"""
Conversation use-cases — business logic for chat sessions.

This layer sits between the HTTP routes and the database repositories.
Routes call these functions; functions call repositories for data access and
providers for LLM streaming.  HTTP concerns (status codes, response models)
stay in the route layer.

The SSE streaming use-case (`stream_message`) is the most complex: it
creates the assistant message row, streams tokens from the provider, checks a
cancellation event between chunks, and saves the assembled content to the DB
in a `finally` block so partial responses are never lost.
"""

import json
import uuid
from collections.abc import AsyncGenerator

from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from llm_sdk.instrumented import CallContext
from llm_sdk.previews import truncate

from app.db import AsyncSessionLocal
from app.db.repositories import conversations as conv_repo
from app.db.repositories import providers as prov_repo
from app.providers.registry import get_provider
from app.routes.http_schemas import (
    ConversationCreate,
    ConversationResponse,
    ConversationWithMessages,
    MessageResponse,
)
from app.sdk_setup import rate_limiter
from app.streaming import cancel_stream as _cancel, register_cancel_event, unregister_cancel_event


async def list_conversations(db: AsyncSession) -> list[ConversationResponse]:
    """Return all conversations ordered by most-recently-updated first."""
    convs = await conv_repo.list_conversations(db)
    return [ConversationResponse.model_validate(c) for c in convs]


async def create_conversation(
    db: AsyncSession, body: ConversationCreate
) -> ConversationResponse:
    """Create a new conversation row and return it."""
    conv = await conv_repo.create_conversation(db, body.provider, body.model, body.title)
    return ConversationResponse.model_validate(conv)


async def get_conversation(
    db: AsyncSession, conversation_id: uuid.UUID
) -> ConversationWithMessages:
    """Fetch a conversation with its full message history.

    Raises 404 if the conversation does not exist.
    """
    conv = await conv_repo.get_conversation(db, conversation_id)
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")
    messages = await conv_repo.get_messages(db, conversation_id)
    return ConversationWithMessages(
        **ConversationResponse.model_validate(conv).model_dump(),
        messages=[MessageResponse.model_validate(m) for m in messages],
    )


async def delete_conversation(
    db: AsyncSession, conversation_id: uuid.UUID
) -> None:
    """Delete a conversation and its messages (cascaded by FK).

    Raises 404 if the conversation does not exist.
    """
    deleted = await conv_repo.delete_conversation(db, conversation_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Conversation not found")


async def stream_message(
    db: AsyncSession,
    conversation_id: uuid.UUID,
    content: str,
) -> AsyncGenerator[dict, None]:
    """Persist the user message, call the provider, and return an SSE generator.

    Flow:
    1. Validate the conversation and provider key exist.
    2. Save the user message and an empty placeholder for the assistant reply.
    3. Commit so the DB is consistent before any streaming starts.
    4. Return an async generator that:
       - yields SSE `chunk` events as tokens arrive
       - checks a cancellation event between each chunk
       - yields `done` (or `error`) after the stream ends
       - saves the full assembled content to the DB in `finally`

    The `done` yield is placed in the `else` block (not `finally`) so that
    a client disconnect (which throws GeneratorExit) never causes a
    `RuntimeError: async generator ignored GeneratorExit`.
    """
    conv = await conv_repo.get_conversation(db, conversation_id)
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")

    provider_key_row = await prov_repo.get_active_provider_key(db, conv.provider)
    if not provider_key_row:
        raise HTTPException(
            status_code=400, detail=f"No active key for provider '{conv.provider}'"
        )

    api_key = provider_key_row.api_key
    provider_name = conv.provider
    model = conv.model

    call_id = str(uuid.uuid4())
    rl_check = await rate_limiter.check_request(provider_name, call_id)
    if not rl_check.accepted:
        raise HTTPException(
            status_code=429,
            detail=f"rate limit exceeded: {rl_check.reason}",
            headers={"Retry-After": str(rl_check.retry_after)},
        )

    await conv_repo.create_message(db, conversation_id, "user", content)
    history = await conv_repo.get_messages(db, conversation_id)
    assistant_msg = await conv_repo.create_message(db, conversation_id, "assistant", "")
    message_id = str(assistant_msg.id)
    conv_id_str = str(conversation_id)

    # Commit before streaming so the user message is durable even if the
    # provider call fails immediately.
    await db.commit()

    provider = get_provider(provider_name)
    cancel_event = register_cancel_event(conv_id_str)
    ctx = CallContext(
        conversation_id=conversation_id,
        message_id=uuid.UUID(message_id),
        input_preview=truncate(content),
    )

    async def event_generator() -> AsyncGenerator[dict, None]:
        accumulated: list[str] = []
        finish_reason = "stop"
        total_tokens = 0
        try:
            async for chunk in provider.stream(history, model, api_key, context=ctx):
                if cancel_event.is_set():
                    finish_reason = "cancelled"
                    break
                if chunk.delta:
                    accumulated.append(chunk.delta)
                    yield {
                        "event": "chunk",
                        "data": json.dumps(
                            {"delta": chunk.delta, "message_id": message_id}
                        ),
                    }
                if chunk.finish_reason:
                    finish_reason = chunk.finish_reason
                if chunk.usage:
                    u = chunk.usage
                    total_tokens = (u.prompt_tokens or 0) + (u.completion_tokens or 0)
        except Exception as e:
            finish_reason = "error"
            yield {"event": "error", "data": json.dumps({"error": str(e)})}
        else:
            # Runs when the try block exits normally (including via break).
            # Safe to yield here because GeneratorExit can't be in-flight.
            yield {
                "event": "done",
                "data": json.dumps(
                    {"message_id": message_id, "finish_reason": finish_reason}
                ),
            }
        finally:
            # Always save accumulated content — even on disconnect or cancel.
            # No yield here: yielding in finally raises RuntimeError on GeneratorExit.
            full_content = "".join(accumulated)
            async with AsyncSessionLocal() as save_db:
                try:
                    await conv_repo.update_message_content(
                        save_db, uuid.UUID(message_id), full_content
                    )
                    await conv_repo.touch_conversation(save_db, conversation_id)
                    await save_db.commit()
                except Exception:
                    await save_db.rollback()
            await rate_limiter.record_tokens(provider_name, call_id, total_tokens)
            unregister_cancel_event(conv_id_str)

    return event_generator()


def cancel_stream(conversation_id: uuid.UUID) -> bool:
    """Signal the active SSE stream for a conversation to stop.

    Returns True if a stream was running, False if there was nothing to cancel.
    """
    return _cancel(str(conversation_id))
