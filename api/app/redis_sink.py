import logging

import redis.asyncio as aioredis

from llm_sdk.events import InferenceEvent

logger = logging.getLogger(__name__)

_STREAM = "stream:inference"


class RedisSink:
    def __init__(self, redis_url: str, maxlen: int = 100000) -> None:
        self._redis_url = redis_url
        self._maxlen = maxlen
        self._client: aioredis.Redis | None = None

    async def start(self) -> None:
        self._client = aioredis.from_url(self._redis_url, decode_responses=True)

    async def stop(self) -> None:
        if self._client:
            await self._client.aclose()
            self._client = None

    async def send(self, event: InferenceEvent) -> None:
        if not self._client:
            return
        try:
            await self._client.xadd(
                _STREAM,
                {"event": event.model_dump_json()},
                maxlen=self._maxlen,
                approximate=True,
            )
        except Exception as exc:
            logger.warning("RedisSink XADD failed: %s", exc)
