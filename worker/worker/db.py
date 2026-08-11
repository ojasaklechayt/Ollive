import asyncpg
import asyncpg.pool

from llm_sdk.events import InferenceEvent


async def insert_inference_log(
    conn: asyncpg.Connection | asyncpg.pool.PoolConnectionProxy,
    event: InferenceEvent,
    input_preview: str,
    output_preview: str,
    redacted: bool,
    redaction_types: list[str],
) -> None:
    await conn.execute(
        """
        INSERT INTO inference_logs (
            event_id, conversation_id, message_id, provider, model, status,
            started_at, ended_at, latency_ms, ttft_ms,
            prompt_tokens, completion_tokens, total_tokens,
            error_type, error_message, input_preview, output_preview, sdk_version,
            redacted, redaction_types
        ) VALUES (
            $1,  $2,  $3,  $4,  $5,  $6,
            $7,  $8,  $9,  $10,
            $11, $12, $13,
            $14, $15, $16, $17, $18,
            $19, $20
        )
        ON CONFLICT (event_id) DO NOTHING
        """,
        event.event_id,
        event.conversation_id,
        event.message_id,
        event.provider,
        event.model,
        event.status,
        event.started_at,
        event.ended_at,
        event.latency_ms,
        event.ttft_ms,
        event.usage.prompt_tokens if event.usage else None,
        event.usage.completion_tokens if event.usage else None,
        event.usage.total_tokens if event.usage else None,
        event.error_type,
        event.error_message,
        input_preview,
        output_preview,
        event.sdk_version,
        redacted,
        redaction_types,
    )
