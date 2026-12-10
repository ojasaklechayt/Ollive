from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import text
from sqlalchemy.engine import RowMapping
from sqlalchemy.ext.asyncio import AsyncSession

from llm_sdk.events import InferenceEvent

_METRICS_GROUP_COLUMNS = {"model": "model", "provider": "provider"}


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


async def get_metrics_totals(db: AsyncSession, cutoff: datetime) -> RowMapping:
    result = await db.execute(
        text("""
            SELECT
                COUNT(*) AS total_requests,
                SUM(CASE WHEN status <> 'success' THEN 1 ELSE 0 END) AS error_count,
                COALESCE(SUM(total_tokens), 0) AS total_tokens,
                ROUND(percentile_cont(0.5) WITHIN GROUP (ORDER BY latency_ms)::numeric) AS p50_latency_ms,
                ROUND(percentile_cont(0.95) WITHIN GROUP (ORDER BY latency_ms)::numeric) AS p95_latency_ms,
                ROUND(percentile_cont(0.99) WITHIN GROUP (ORDER BY latency_ms)::numeric) AS p99_latency_ms,
                ROUND(percentile_cont(0.5)  WITHIN GROUP (ORDER BY ttft_ms)
                      FILTER (WHERE ttft_ms IS NOT NULL)::numeric) AS p50_ttft_ms,
                ROUND(percentile_cont(0.95) WITHIN GROUP (ORDER BY ttft_ms)
                      FILTER (WHERE ttft_ms IS NOT NULL)::numeric) AS p95_ttft_ms
            FROM inference_logs
            WHERE started_at >= :cutoff
        """),
        {"cutoff": cutoff},
    )
    return result.mappings().one()


async def get_metrics_by_group(
    db: AsyncSession, cutoff: datetime, group_by: str
) -> Sequence[RowMapping]:
    column = _METRICS_GROUP_COLUMNS[group_by]
    result = await db.execute(
        text(f"""
            SELECT
                {column} AS grp,
                COUNT(*) AS total_requests,
                SUM(CASE WHEN status <> 'success' THEN 1 ELSE 0 END) AS error_count,
                COALESCE(SUM(total_tokens), 0) AS total_tokens,
                ROUND(percentile_cont(0.5)  WITHIN GROUP (ORDER BY latency_ms)::numeric) AS p50_latency_ms,
                ROUND(percentile_cont(0.95) WITHIN GROUP (ORDER BY latency_ms)::numeric) AS p95_latency_ms
            FROM inference_logs
            WHERE started_at >= :cutoff
            GROUP BY {column}
            ORDER BY total_requests DESC
        """),
        {"cutoff": cutoff},
    )
    return result.mappings().all()


async def get_metrics_errors_by_type(
    db: AsyncSession, cutoff: datetime
) -> Sequence[RowMapping]:
    result = await db.execute(
        text("""
            SELECT
                COALESCE(error_type, 'unknown') AS error_type,
                COUNT(*) AS count
            FROM inference_logs
            WHERE started_at >= :cutoff
              AND status <> 'success'
            GROUP BY error_type
            ORDER BY count DESC
        """),
        {"cutoff": cutoff},
    )
    return result.mappings().all()


async def get_recent_failures(
    db: AsyncSession, cutoff: datetime
) -> Sequence[RowMapping]:
    result = await db.execute(
        text("""
            SELECT
                event_id, conversation_id, provider, model, status,
                error_type, error_message, latency_ms, started_at
            FROM inference_logs
            WHERE started_at >= :cutoff
              AND status <> 'success'
            ORDER BY started_at DESC
            LIMIT 20
        """),
        {"cutoff": cutoff},
    )
    return result.mappings().all()


async def get_metrics_timeseries(
    db: AsyncSession, cutoff: datetime, bucket: int
) -> Sequence[RowMapping]:
    result = await db.execute(
        text("""
            SELECT
                to_timestamp(
                    floor(extract(epoch FROM started_at) / (:bucket * 60)) * (:bucket * 60)
                ) AS bucket,
                COUNT(*) AS requests,
                SUM(CASE WHEN status <> 'success' THEN 1 ELSE 0 END) AS errors,
                ROUND(percentile_cont(0.95) WITHIN GROUP (ORDER BY latency_ms)::numeric) AS p95_latency_ms,
                COALESCE(SUM(total_tokens), 0) AS total_tokens
            FROM inference_logs
            WHERE started_at >= :cutoff
            GROUP BY bucket
            ORDER BY bucket ASC
        """),
        {"cutoff": cutoff, "bucket": bucket},
    )
    return result.mappings().all()
