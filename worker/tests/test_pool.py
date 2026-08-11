import asyncio
import json
import logging
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from worker.config import settings
from worker.main import _process, main

VALID_EVENT = json.dumps({
    "event_id": "00000000-0000-0000-0000-000000000001",
    "conversation_id": "00000000-0000-0000-0000-000000000002",
    "message_id": "00000000-0000-0000-0000-000000000003",
    "provider": "anthropic",
    "model": "claude-sonnet-4-5",
    "status": "success",
    "started_at": "2024-01-01T00:00:00+00:00",
    "ended_at": "2024-01-01T00:00:01+00:00",
    "latency_ms": 1000,
    "input_preview": "hello",
    "output_preview": "world",
    "sdk_version": "0.1.0",
})


def _make_pool_mock() -> tuple[MagicMock, AsyncMock]:
    """Return (mock_pool, mock_conn) wired for `async with pool.acquire() as conn`."""
    mock_conn = AsyncMock()
    mock_ctx = MagicMock()
    mock_ctx.__aenter__ = AsyncMock(return_value=mock_conn)
    mock_ctx.__aexit__ = AsyncMock(return_value=False)
    mock_pool = MagicMock()
    mock_pool.acquire.return_value = mock_ctx
    mock_pool.close = AsyncMock()
    return mock_pool, mock_conn


def test_pool_created_on_startup() -> None:
    async def run() -> None:
        with (
            patch("worker.main.aioredis.from_url") as mock_redis,
            patch("worker.main.asyncpg.create_pool") as mock_create_pool,
        ):
            mock_pool, _ = _make_pool_mock()
            mock_create_pool.return_value = mock_pool
            mock_r = AsyncMock()
            mock_redis.return_value = mock_r
            mock_r.xgroup_create.return_value = None
            # CancelledError is BaseException — escapes except Exception and exits the loop
            mock_r.xautoclaim.side_effect = asyncio.CancelledError()

            with pytest.raises(asyncio.CancelledError):
                await main()

            mock_create_pool.assert_called_once_with(
                settings.asyncpg_dsn,
                max_size=settings.pool_max_size,
            )

    asyncio.run(run())


def test_pool_closed_on_shutdown() -> None:
    async def run() -> None:
        with (
            patch("worker.main.aioredis.from_url") as mock_redis,
            patch("worker.main.asyncpg.create_pool") as mock_create_pool,
        ):
            mock_pool, _ = _make_pool_mock()
            mock_create_pool.return_value = mock_pool
            mock_r = AsyncMock()
            mock_redis.return_value = mock_r
            mock_r.xgroup_create.return_value = None
            mock_r.xautoclaim.side_effect = asyncio.CancelledError()

            with pytest.raises(asyncio.CancelledError):
                await main()

            mock_pool.close.assert_called_once()

    asyncio.run(run())


def test_insert_failure_leaves_message_unacked() -> None:
    async def run() -> None:
        mock_pool, mock_conn = _make_pool_mock()
        mock_r = AsyncMock()

        with patch("worker.main.insert_inference_log", side_effect=Exception("DB error")):
            await _process(mock_r, mock_pool, "1-0", {"event": VALID_EVENT})

        mock_r.xack.assert_not_called()

    asyncio.run(run())


def test_pool_startup_failure_is_logged(caplog: pytest.LogCaptureFixture) -> None:
    async def run() -> None:
        with (
            patch("worker.main.aioredis.from_url"),
            patch("worker.main.asyncpg.create_pool", side_effect=Exception("connection refused")),
        ):
            with caplog.at_level(logging.ERROR, logger="worker.main"):
                with pytest.raises(Exception, match="connection refused"):
                    await main()

        assert "Pool startup failed" in caplog.text

    asyncio.run(run())
