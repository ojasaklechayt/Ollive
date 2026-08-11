from app.config import settings
from app.rate_limiter import ProviderLimits, RateLimiter
from app.redis_sink import RedisSink
from llm_sdk.transport import AsyncQueueDispatcher

_sink = RedisSink(redis_url=settings.redis_url)
dispatcher = AsyncQueueDispatcher(sink=_sink, maxsize=1024)

rate_limiter = RateLimiter(
    redis_url=settings.redis_url,
    limits={
        "anthropic": ProviderLimits(
            request_limit=settings.rate_limit_anthropic_requests,
            token_limit=settings.rate_limit_anthropic_tokens,
        ),
        "openai": ProviderLimits(
            request_limit=settings.rate_limit_openai_requests,
            token_limit=settings.rate_limit_openai_tokens,
        ),
        "gemini": ProviderLimits(
            request_limit=settings.rate_limit_gemini_requests,
            token_limit=settings.rate_limit_gemini_tokens,
        ),
    },
)
