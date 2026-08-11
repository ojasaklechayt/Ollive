import logging
import time
from dataclasses import dataclass

import redis.asyncio as aioredis

logger = logging.getLogger(__name__)

# Atomically removes expired request entries and checks whether the budget allows
# a new request. Returns {1, 0} on accept, {0, retry_after} on reject.
# Does NOT ZADD — the call is added to the window only after both checks pass.
_LUA_CHECK_REQUESTS = """
redis.call('ZREMRANGEBYSCORE', KEYS[1], 0, ARGV[1] - ARGV[2])
local count = redis.call('ZCARD', KEYS[1])
if count >= tonumber(ARGV[3]) then
    local oldest = redis.call('ZRANGE', KEYS[1], 0, 0, 'WITHSCORES')
    local retry_after
    if #oldest > 0 then
        retry_after = math.max(1, tonumber(ARGV[2]) - (tonumber(ARGV[1]) - tonumber(oldest[2])))
    else
        retry_after = tonumber(ARGV[2])
    end
    return {0, retry_after}
end
return {1, 0}
"""


@dataclass
class ProviderLimits:
    request_limit: int | None  # None = unlimited
    token_limit: int | None    # None = unlimited


@dataclass
class RateCheckResult:
    accepted: bool
    retry_after: int  # seconds; 0 when accepted
    reason: str       # "" when accepted, "requests" or "tokens" when rejected


class RateLimiter:
    def __init__(self, redis_url: str, limits: dict[str, ProviderLimits]) -> None:
        self._redis_url = redis_url
        self._limits = limits
        self._client: aioredis.Redis | None = None

    async def start(self) -> None:
        self._client = aioredis.from_url(self._redis_url, decode_responses=True)

    async def stop(self) -> None:
        if self._client:
            await self._client.aclose()
            self._client = None

    async def check_request(self, provider: str, call_id: str) -> RateCheckResult:
        limits = self._limits.get(provider)
        if limits is None or (limits.request_limit is None and limits.token_limit is None):
            return RateCheckResult(accepted=True, retry_after=0, reason="")

        if self._client is None:
            logger.warning("RateLimiter: Redis client not started, failing open for provider=%s", provider)
            return RateCheckResult(accepted=True, retry_after=0, reason="")

        try:
            now = int(time.time())
            window = 60

            if limits.request_limit is not None:
                result = await self._client.eval(
                    _LUA_CHECK_REQUESTS,
                    1,
                    f"rl:{provider}:req",
                    str(now),
                    str(window),
                    str(limits.request_limit),
                )
                if int(result[0]) == 0:
                    await self._incr_rejected(provider)
                    return RateCheckResult(
                        accepted=False,
                        retry_after=int(result[1]),
                        reason="requests",
                    )

            if limits.token_limit is not None:
                ts_key = f"rl:{provider}:tok_ts"
                cnt_key = f"rl:{provider}:tok_cnt"
                window_start = now - window

                old_members = await self._client.zrangebyscore(ts_key, 0, window_start)
                if old_members:
                    pipe = self._client.pipeline()
                    pipe.zremrangebyscore(ts_key, 0, window_start)
                    pipe.hdel(cnt_key, *old_members)
                    await pipe.execute()

                members_with_scores = await self._client.zrangebyscore(
                    ts_key, window_start, "+inf", withscores=True
                )
                if members_with_scores:
                    call_ids = [m for m, _ in members_with_scores]
                    scores = [s for _, s in members_with_scores]
                    counts = await self._client.hmget(cnt_key, *call_ids)
                    total_tokens = sum(int(c) for c in counts if c is not None)
                else:
                    total_tokens = 0
                    scores = []

                if total_tokens >= limits.token_limit:
                    oldest_score = min(scores) if scores else now
                    retry_after = max(1, window - (now - int(oldest_score)))
                    await self._incr_rejected(provider)
                    return RateCheckResult(
                        accepted=False,
                        retry_after=retry_after,
                        reason="tokens",
                    )

            req_key = f"rl:{provider}:req"
            pipe = self._client.pipeline()
            pipe.zadd(req_key, {call_id: now})
            pipe.expire(req_key, window + 1)
            await pipe.execute()
            await self._incr_accepted(provider)
            return RateCheckResult(accepted=True, retry_after=0, reason="")

        except Exception as exc:
            logger.warning("RateLimiter: Redis error, failing open for provider=%s: %s", provider, exc)
            return RateCheckResult(accepted=True, retry_after=0, reason="")

    async def record_tokens(self, provider: str, call_id: str, token_count: int) -> None:
        if self._client is None or token_count <= 0:
            return
        try:
            now = int(time.time())
            ts_key = f"rl:{provider}:tok_ts"
            cnt_key = f"rl:{provider}:tok_cnt"
            pipe = self._client.pipeline()
            pipe.zadd(ts_key, {call_id: now})
            pipe.hset(cnt_key, call_id, token_count)
            pipe.expire(ts_key, 61)
            pipe.expire(cnt_key, 61)
            await pipe.execute()
        except Exception as exc:
            logger.warning("RateLimiter: record_tokens failed for provider=%s: %s", provider, exc)

    async def get_stats(self) -> list[dict]:
        result = []
        for provider in self._limits:
            if self._client is None:
                result.append({"provider": provider, "accepted_count": 0, "rejected_count": 0})
                continue
            try:
                accepted = int(await self._client.get(f"rl:{provider}:accepted") or 0)
                rejected = int(await self._client.get(f"rl:{provider}:rejected") or 0)
            except Exception:
                accepted = rejected = 0
            result.append({"provider": provider, "accepted_count": accepted, "rejected_count": rejected})
        return result

    async def _incr_accepted(self, provider: str) -> None:
        try:
            await self._client.incr(f"rl:{provider}:accepted")
        except Exception:
            pass

    async def _incr_rejected(self, provider: str) -> None:
        try:
            await self._client.incr(f"rl:{provider}:rejected")
        except Exception:
            pass
