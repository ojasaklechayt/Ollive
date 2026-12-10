from collections.abc import Sequence

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from llm_sdk.events import InferenceEvent

from .inference_log import InferenceLog


async def insert_inference_log(
    db: AsyncSession,
    event: InferenceEvent,
    *,
    redacted: bool = False,
    redaction_types: Sequence[str] = (),
) -> None:
    """Persist an event once, with transaction ownership left to the caller."""
    statement = (
        insert(InferenceLog)
        .values(
            event_id=event.event_id,
            conversation_id=event.conversation_id,
            message_id=event.message_id,
            provider=event.provider,
            model=event.model,
            status=event.status,
            started_at=event.started_at,
            ended_at=event.ended_at,
            latency_ms=event.latency_ms,
            ttft_ms=event.ttft_ms,
            prompt_tokens=event.usage.prompt_tokens if event.usage else None,
            completion_tokens=event.usage.completion_tokens if event.usage else None,
            total_tokens=event.usage.total_tokens if event.usage else None,
            error_type=event.error_type,
            error_message=event.error_message,
            input_preview=event.input_preview,
            output_preview=event.output_preview,
            sdk_version=event.sdk_version,
            redacted=redacted,
            redaction_types=list(redaction_types),
        )
        .on_conflict_do_nothing(index_elements=[InferenceLog.event_id])
    )
    await db.execute(statement)
