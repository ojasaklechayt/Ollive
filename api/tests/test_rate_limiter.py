"""
Unit tests for app.rate_limiter using unittest.mock to avoid a live Redis dependency.

Each test constructs a RateLimiter with a mocked aioredis client so the Redis
protocol calls can be verified and return values controlled in isolation.
"""

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.rate_limiter import ProviderLimits, RateCheckResult, RateLimiter


def _make_limiter(request_limit=None, token_limit=None, provider="anthropic"):
    """Return a RateLimiter pre-wired with a mock Redis client."""
    limiter = RateLimiter(
        redis_url="redis://localhost:6379",
        limits={provider: ProviderLimits(request_limit=request_limit, token_limit=token_limit)},
    )
    client = AsyncMock()
    # pipeline() is synchronous and returns a context with async execute()
    pipe = AsyncMock()
    pipe.zadd = MagicMock()
    pipe.expire = MagicMock()
    pipe.zremrangebyscore = MagicMock()
    pipe.hdel = MagicMock()
    pipe.execute = AsyncMock(return_value=[])
    client.pipeline = MagicMock(return_value=pipe)
    limiter._client = client
    return limiter, client, pipe


# ---------------------------------------------------------------------------
# No-limit fast path
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_no_limits_accepts_immediately():
    limiter, client, _ = _make_limiter(request_limit=None, token_limit=None)
    result = await limiter.check_request("anthropic", "call-1")
    assert result.accepted is True
    client.eval.assert_not_called()


@pytest.mark.asyncio
async def test_unknown_provider_accepts_immediately():
    limiter, client, _ = _make_limiter(request_limit=5, token_limit=None)
    result = await limiter.check_request("gemini", "call-1")
    assert result.accepted is True
    client.eval.assert_not_called()


# ---------------------------------------------------------------------------
# Request budget
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_request_budget_under_limit_accepts():
    limiter, client, pipe = _make_limiter(request_limit=5)
    # Lua returns accepted
    client.eval = AsyncMock(return_value=[1, 0])
    client.incr = AsyncMock()

    result = await limiter.check_request("anthropic", "call-1")

    assert result.accepted is True
    assert result.reason == ""
    pipe.zadd.assert_called_once()


@pytest.mark.asyncio
async def test_request_budget_at_limit_rejects():
    limiter, client, _ = _make_limiter(request_limit=5)
    # Lua returns rejected with a 30-second retry-after
    client.eval = AsyncMock(return_value=[0, 30])
    client.incr = AsyncMock()

    result = await limiter.check_request("anthropic", "call-1")

    assert result.accepted is False
    assert result.reason == "requests"
    assert result.retry_after == 30


@pytest.mark.asyncio
async def test_request_rejected_increments_rejected_counter():
    limiter, client, _ = _make_limiter(request_limit=5)
    client.eval = AsyncMock(return_value=[0, 10])
    client.incr = AsyncMock()

    await limiter.check_request("anthropic", "call-1")

    client.incr.assert_called_once_with("rl:anthropic:rejected")


@pytest.mark.asyncio
async def test_request_accepted_increments_accepted_counter():
    limiter, client, pipe = _make_limiter(request_limit=5)
    client.eval = AsyncMock(return_value=[1, 0])
    client.incr = AsyncMock()

    await limiter.check_request("anthropic", "call-1")

    client.incr.assert_called_once_with("rl:anthropic:accepted")


# ---------------------------------------------------------------------------
# Token budget
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_token_budget_under_limit_accepts():
    limiter, client, pipe = _make_limiter(token_limit=1000)
    # zrangebyscore for old members: none
    client.zrangebyscore = AsyncMock(side_effect=[
        [],                           # old members (cleanup)
        [("call-0", 1000000.0)],      # in-window members
    ])
    client.hmget = AsyncMock(return_value=["500"])  # 500 tokens used
    client.incr = AsyncMock()

    result = await limiter.check_request("anthropic", "call-1")

    assert result.accepted is True
    assert result.reason == ""


@pytest.mark.asyncio
async def test_token_budget_at_limit_rejects():
    limiter, client, _ = _make_limiter(token_limit=1000)
    client.zrangebyscore = AsyncMock(side_effect=[
        [],
        [("call-0", 1000000.0)],
    ])
    client.hmget = AsyncMock(return_value=["1000"])  # exactly at limit
    client.incr = AsyncMock()

    result = await limiter.check_request("anthropic", "call-1")

    assert result.accepted is False
    assert result.reason == "tokens"
    assert result.retry_after >= 1


@pytest.mark.asyncio
async def test_token_budget_exceeded_rejects():
    limiter, client, _ = _make_limiter(token_limit=500)
    client.zrangebyscore = AsyncMock(side_effect=[
        [],
        [("call-0", 1000000.0)],
    ])
    client.hmget = AsyncMock(return_value=["800"])  # over limit
    client.incr = AsyncMock()

    result = await limiter.check_request("anthropic", "call-1")

    assert result.accepted is False
    assert result.reason == "tokens"


@pytest.mark.asyncio
async def test_empty_token_window_accepts():
    limiter, client, pipe = _make_limiter(token_limit=1000)
    # No entries in the window at all
    client.zrangebyscore = AsyncMock(side_effect=[[], []])
    client.incr = AsyncMock()

    result = await limiter.check_request("anthropic", "call-1")

    assert result.accepted is True
    client.hmget.assert_not_called()


# ---------------------------------------------------------------------------
# record_tokens
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_record_tokens_writes_to_redis():
    limiter, client, pipe = _make_limiter(token_limit=1000)

    await limiter.record_tokens("anthropic", "call-1", 250)

    pipe.zadd.assert_called_once()
    pipe.hset.assert_called_once()
    pipe.expire.call_count == 2


@pytest.mark.asyncio
async def test_record_tokens_zero_is_noop():
    limiter, client, pipe = _make_limiter(token_limit=1000)

    await limiter.record_tokens("anthropic", "call-1", 0)

    pipe.zadd.assert_not_called()


@pytest.mark.asyncio
async def test_record_tokens_negative_is_noop():
    limiter, client, pipe = _make_limiter(token_limit=1000)

    await limiter.record_tokens("anthropic", "call-1", -5)

    pipe.zadd.assert_not_called()


# ---------------------------------------------------------------------------
# Fail-open on Redis unavailability
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_fail_open_when_client_is_none():
    limiter = RateLimiter(
        redis_url="redis://localhost:0",
        limits={"anthropic": ProviderLimits(request_limit=1, token_limit=None)},
    )
    # _client is None (start() never called)
    result = await limiter.check_request("anthropic", "call-1")
    assert result.accepted is True


@pytest.mark.asyncio
async def test_fail_open_on_redis_error():
    limiter, client, _ = _make_limiter(request_limit=5)
    client.eval = AsyncMock(side_effect=ConnectionError("Redis unavailable"))

    result = await limiter.check_request("anthropic", "call-1")

    assert result.accepted is True


@pytest.mark.asyncio
async def test_record_tokens_noop_when_client_is_none():
    limiter = RateLimiter(
        redis_url="redis://localhost:0",
        limits={"anthropic": ProviderLimits(request_limit=None, token_limit=1000)},
    )
    # Should not raise
    await limiter.record_tokens("anthropic", "call-1", 500)


# ---------------------------------------------------------------------------
# get_stats
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_get_stats_returns_counts():
    limiter, client, _ = _make_limiter(request_limit=10)
    client.get = AsyncMock(side_effect=["42", "3"])

    stats = await limiter.get_stats()

    assert stats == [{"provider": "anthropic", "accepted_count": 42, "rejected_count": 3}]


@pytest.mark.asyncio
async def test_get_stats_zeroed_when_client_none():
    limiter = RateLimiter(
        redis_url="redis://localhost:0",
        limits={"anthropic": ProviderLimits(request_limit=5, token_limit=None)},
    )

    stats = await limiter.get_stats()

    assert stats == [{"provider": "anthropic", "accepted_count": 0, "rejected_count": 0}]


@pytest.mark.asyncio
async def test_get_stats_zeroed_on_redis_error():
    limiter, client, _ = _make_limiter(request_limit=10)
    client.get = AsyncMock(side_effect=ConnectionError("Redis down"))

    stats = await limiter.get_stats()

    assert stats == [{"provider": "anthropic", "accepted_count": 0, "rejected_count": 0}]
