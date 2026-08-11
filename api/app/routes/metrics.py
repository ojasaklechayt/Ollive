from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Query
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.deps import get_db
from app.sdk_setup import rate_limiter

router = APIRouter(prefix="/metrics", tags=["metrics"])

_WINDOW_MINUTES = {"1h": 60, "6h": 360, "24h": 1440, "7d": 10080}
_BUCKET_MINUTES = {"1h": 5, "6h": 15, "24h": 60, "7d": 360}


@router.get("/summary")
async def metrics_summary(
    window: str = Query("1h", pattern="^(1h|6h|24h|7d)$"),
    group_by: str = Query("model", pattern="^(model|provider)$"),
    db: AsyncSession = Depends(get_db),
):
    minutes = _WINDOW_MINUTES[window]
    bucket = _BUCKET_MINUTES[window]
    cutoff = datetime.now(tz=timezone.utc) - timedelta(minutes=minutes)

    # Overall aggregates
    overall = (await db.execute(text("""
        SELECT
            COUNT(*)                                                              AS total_requests,
            SUM(CASE WHEN status <> 'success' THEN 1 ELSE 0 END)                AS error_count,
            COALESCE(SUM(total_tokens), 0)                                       AS total_tokens,
            ROUND(percentile_cont(0.5) WITHIN GROUP (ORDER BY latency_ms)::numeric)  AS p50_latency_ms,
            ROUND(percentile_cont(0.95) WITHIN GROUP (ORDER BY latency_ms)::numeric) AS p95_latency_ms,
            ROUND(percentile_cont(0.99) WITHIN GROUP (ORDER BY latency_ms)::numeric) AS p99_latency_ms,
            ROUND(percentile_cont(0.5)  WITHIN GROUP (ORDER BY ttft_ms)
                  FILTER (WHERE ttft_ms IS NOT NULL)::numeric)                   AS p50_ttft_ms,
            ROUND(percentile_cont(0.95) WITHIN GROUP (ORDER BY ttft_ms)
                  FILTER (WHERE ttft_ms IS NOT NULL)::numeric)                   AS p95_ttft_ms
        FROM inference_logs
        WHERE started_at >= :cutoff
    """), {"cutoff": cutoff})).mappings().one()

    total = int(overall["total_requests"] or 0)
    error_count = int(overall["error_count"] or 0)
    total_tokens = int(overall["total_tokens"] or 0)

    # By-group breakdown
    by_group_rows = (await db.execute(text(f"""
        SELECT
            {group_by}                                                                AS grp,
            COUNT(*)                                                                  AS total_requests,
            SUM(CASE WHEN status <> 'success' THEN 1 ELSE 0 END)                     AS error_count,
            COALESCE(SUM(total_tokens), 0)                                            AS total_tokens,
            ROUND(percentile_cont(0.5)  WITHIN GROUP (ORDER BY latency_ms)::numeric) AS p50_latency_ms,
            ROUND(percentile_cont(0.95) WITHIN GROUP (ORDER BY latency_ms)::numeric) AS p95_latency_ms
        FROM inference_logs
        WHERE started_at >= :cutoff
        GROUP BY {group_by}
        ORDER BY total_requests DESC
    """), {"cutoff": cutoff})).mappings().all()

    # Error breakdown
    error_rows = (await db.execute(text("""
        SELECT
            COALESCE(error_type, 'unknown') AS error_type,
            COUNT(*) AS count
        FROM inference_logs
        WHERE started_at >= :cutoff
          AND status <> 'success'
        GROUP BY error_type
        ORDER BY count DESC
    """), {"cutoff": cutoff})).mappings().all()

    # Recent failures (last 20)
    failure_rows = (await db.execute(text("""
        SELECT
            event_id, conversation_id, provider, model, status,
            error_type, error_message, latency_ms, started_at
        FROM inference_logs
        WHERE started_at >= :cutoff
          AND status <> 'success'
        ORDER BY started_at DESC
        LIMIT 20
    """), {"cutoff": cutoff})).mappings().all()

    # Time series bucketed
    ts_rows = (await db.execute(text("""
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
    """), {"cutoff": cutoff, "bucket": bucket})).mappings().all()

    requests_per_min = round(total / minutes, 3) if minutes else 0
    tokens_per_min = round(total_tokens / minutes, 1) if minutes else 0

    return {
        "window": window,
        "group_by": group_by,
        "total_requests": total,
        "error_count": error_count,
        "error_rate": round(error_count / total, 4) if total else 0,
        "requests_per_min": requests_per_min,
        "tokens_per_min": tokens_per_min,
        "p50_latency_ms": _maybe_int(overall["p50_latency_ms"]),
        "p95_latency_ms": _maybe_int(overall["p95_latency_ms"]),
        "p99_latency_ms": _maybe_int(overall["p99_latency_ms"]),
        "p50_ttft_ms": _maybe_int(overall["p50_ttft_ms"]),
        "p95_ttft_ms": _maybe_int(overall["p95_ttft_ms"]),
        "by_group": [
            {
                "group": r["grp"],
                "total_requests": int(r["total_requests"]),
                "error_count": int(r["error_count"]),
                "total_tokens": int(r["total_tokens"]),
                "p50_latency_ms": _maybe_int(r["p50_latency_ms"]),
                "p95_latency_ms": _maybe_int(r["p95_latency_ms"]),
            }
            for r in by_group_rows
        ],
        "errors_by_type": [
            {"error_type": r["error_type"], "count": int(r["count"])}
            for r in error_rows
        ],
        "recent_failures": [
            {
                "event_id": str(r["event_id"]),
                "conversation_id": str(r["conversation_id"]),
                "provider": r["provider"],
                "model": r["model"],
                "status": r["status"],
                "error_type": r["error_type"],
                "error_message": r["error_message"],
                "latency_ms": r["latency_ms"],
                "started_at": r["started_at"].isoformat() if r["started_at"] else None,
            }
            for r in failure_rows
        ],
        "timeseries": [
            {
                "bucket": r["bucket"].isoformat() if r["bucket"] else None,
                "requests": int(r["requests"]),
                "errors": int(r["errors"]),
                "p95_latency_ms": _maybe_int(r["p95_latency_ms"]),
                "total_tokens": int(r["total_tokens"]),
            }
            for r in ts_rows
        ],
    }


@router.get("/rate-limits")
async def rate_limits_metrics():
    return await rate_limiter.get_stats()


def _maybe_int(v) -> int | None:
    return int(v) if v is not None else None
