from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import Numeric, case, cast, extract, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import RowMapping
from sqlalchemy.ext.asyncio import AsyncSession

from llm_sdk.events import InferenceEvent

from app.db.models import InferenceLog

_METRICS_GROUP_COLUMNS = {
    "model": InferenceLog.model,
    "provider": InferenceLog.provider,
}


async def upsert_inference_log(db: AsyncSession, event: InferenceEvent) -> None:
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
        )
        .on_conflict_do_nothing(index_elements=[InferenceLog.event_id])
    )
    await db.execute(statement)


def _error_count():
    return func.sum(case((InferenceLog.status != "success", 1), else_=0))


def _total_tokens():
    return func.coalesce(func.sum(InferenceLog.total_tokens), 0)


def _latency_percentile(percentile: float):
    value = func.percentile_cont(percentile).within_group(InferenceLog.latency_ms)
    return func.round(cast(value, Numeric))


def _ttft_percentile(percentile: float):
    value = (
        func.percentile_cont(percentile)
        .within_group(InferenceLog.ttft_ms)
        .filter(InferenceLog.ttft_ms.is_not(None))
    )
    return func.round(cast(value, Numeric))


async def get_metrics_totals(db: AsyncSession, cutoff: datetime) -> RowMapping:
    statement = select(
        func.count().label("total_requests"),
        _error_count().label("error_count"),
        _total_tokens().label("total_tokens"),
        _latency_percentile(0.5).label("p50_latency_ms"),
        _latency_percentile(0.95).label("p95_latency_ms"),
        _latency_percentile(0.99).label("p99_latency_ms"),
        _ttft_percentile(0.5).label("p50_ttft_ms"),
        _ttft_percentile(0.95).label("p95_ttft_ms"),
    ).where(InferenceLog.started_at >= cutoff)
    result = await db.execute(statement)
    return result.mappings().one()


async def get_metrics_by_group(
    db: AsyncSession, cutoff: datetime, group_by: str
) -> Sequence[RowMapping]:
    column = _METRICS_GROUP_COLUMNS[group_by]
    total_requests = func.count().label("total_requests")
    statement = (
        select(
            column.label("grp"),
            total_requests,
            _error_count().label("error_count"),
            _total_tokens().label("total_tokens"),
            _latency_percentile(0.5).label("p50_latency_ms"),
            _latency_percentile(0.95).label("p95_latency_ms"),
        )
        .where(InferenceLog.started_at >= cutoff)
        .group_by(column)
        .order_by(total_requests.desc())
    )
    result = await db.execute(statement)
    return result.mappings().all()


async def get_metrics_errors_by_type(
    db: AsyncSession, cutoff: datetime
) -> Sequence[RowMapping]:
    count = func.count().label("count")
    statement = (
        select(func.coalesce(InferenceLog.error_type, "unknown").label("error_type"), count)
        .where(InferenceLog.started_at >= cutoff, InferenceLog.status != "success")
        .group_by(InferenceLog.error_type)
        .order_by(count.desc())
    )
    result = await db.execute(statement)
    return result.mappings().all()


async def get_recent_failures(
    db: AsyncSession, cutoff: datetime
) -> Sequence[RowMapping]:
    statement = (
        select(
            InferenceLog.event_id,
            InferenceLog.conversation_id,
            InferenceLog.provider,
            InferenceLog.model,
            InferenceLog.status,
            InferenceLog.error_type,
            InferenceLog.error_message,
            InferenceLog.latency_ms,
            InferenceLog.started_at,
        )
        .where(InferenceLog.started_at >= cutoff, InferenceLog.status != "success")
        .order_by(InferenceLog.started_at.desc())
        .limit(20)
    )
    result = await db.execute(statement)
    return result.mappings().all()


async def get_metrics_timeseries(
    db: AsyncSession, cutoff: datetime, bucket: int
) -> Sequence[RowMapping]:
    bucket_seconds = bucket * 60
    started_epoch = extract("epoch", InferenceLog.started_at)
    bucket_start = func.to_timestamp(
        func.floor(started_epoch / bucket_seconds) * bucket_seconds
    ).label("bucket")
    statement = (
        select(
            bucket_start,
            func.count().label("requests"),
            _error_count().label("errors"),
            _latency_percentile(0.95).label("p95_latency_ms"),
            _total_tokens().label("total_tokens"),
        )
        .where(InferenceLog.started_at >= cutoff)
        .group_by("bucket")
        .order_by(bucket_start.asc())
    )
    result = await db.execute(statement)
    return result.mappings().all()
