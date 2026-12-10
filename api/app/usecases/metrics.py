from datetime import datetime, timedelta, timezone

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.repositories import inference_logs as logs_repo

_WINDOW_MINUTES = {"1h": 60, "6h": 360, "24h": 1440, "7d": 10080}
_BUCKET_MINUTES = {"1h": 5, "6h": 15, "24h": 60, "7d": 360}


async def get_metrics_summary(db: AsyncSession, window: str, group_by: str):
    """Build the inference metrics summary for the requested window and grouping."""
    minutes = _WINDOW_MINUTES[window]
    bucket = _BUCKET_MINUTES[window]
    cutoff = datetime.now(tz=timezone.utc) - timedelta(minutes=minutes)

    overall = await logs_repo.get_metrics_totals(db, cutoff)
    total = int(overall["total_requests"] or 0)
    error_count = int(overall["error_count"] or 0)
    total_tokens = int(overall["total_tokens"] or 0)

    by_group_rows = await logs_repo.get_metrics_by_group(db, cutoff, group_by)
    error_rows = await logs_repo.get_metrics_errors_by_type(db, cutoff)
    failure_rows = await logs_repo.get_recent_failures(db, cutoff)
    ts_rows = await logs_repo.get_metrics_timeseries(db, cutoff, bucket)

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


def _maybe_int(v) -> int | None:
    return int(v) if v is not None else None
