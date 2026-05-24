from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from llm_sdk.events import InferenceEvent


async def upsert_inference_log(db: AsyncSession, event: InferenceEvent) -> None:
    await db.execute(
        text("""
            INSERT INTO inference_logs (
                event_id, conversation_id, message_id, provider, model, status,
                started_at, ended_at, latency_ms, ttft_ms,
                prompt_tokens, completion_tokens, total_tokens,
                error_type, error_message, input_preview, output_preview, sdk_version
            ) VALUES (
                :event_id, :conversation_id, :message_id, :provider, :model, :status,
                :started_at, :ended_at, :latency_ms, :ttft_ms,
                :prompt_tokens, :completion_tokens, :total_tokens,
                :error_type, :error_message, :input_preview, :output_preview, :sdk_version
            )
            ON CONFLICT (event_id) DO NOTHING
        """),
        {
            "event_id": event.event_id,
            "conversation_id": event.conversation_id,
            "message_id": event.message_id,
            "provider": event.provider,
            "model": event.model,
            "status": event.status,
            "started_at": event.started_at,
            "ended_at": event.ended_at,
            "latency_ms": event.latency_ms,
            "ttft_ms": event.ttft_ms,
            "prompt_tokens": event.usage.prompt_tokens if event.usage else None,
            "completion_tokens": event.usage.completion_tokens if event.usage else None,
            "total_tokens": event.usage.total_tokens if event.usage else None,
            "error_type": event.error_type,
            "error_message": event.error_message,
            "input_preview": event.input_preview,
            "output_preview": event.output_preview,
            "sdk_version": event.sdk_version,
        },
    )
