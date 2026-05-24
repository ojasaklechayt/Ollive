from app.config import settings
from app.redis_sink import RedisSink
from llm_sdk.transport import AsyncQueueDispatcher

_sink = RedisSink(redis_url=settings.redis_url)
dispatcher = AsyncQueueDispatcher(sink=_sink, maxsize=1024)
