import hmac
import logging

from fastapi import Header, HTTPException, Request

from app.config import settings

logger = logging.getLogger(__name__)


def check_body_size(content_length: int | None = Header(default=None)) -> None:
    # Content-Length is client-supplied and absent for chunked-encoding requests.
    # httpx always sends Content-Length for in-memory bodies, covering all current SDK senders.
    if content_length is not None and content_length > 65_536:
        raise HTTPException(status_code=413, detail="Request body too large")


def verify_ingest_token(authorization: str | None = Header(default=None)) -> None:
    # Never log `authorization` or any token substring — only the event category.
    if authorization is None or not authorization.startswith("Bearer "):
        logger.warning("ingest auth failed")
        raise HTTPException(status_code=401, detail="Unauthorized")
    token = authorization[7:]
    if not hmac.compare_digest(token.encode("utf-8"), settings.ingest_token.encode("utf-8")):
        logger.warning("ingest auth failed")
        raise HTTPException(status_code=401, detail="Unauthorized")


async def check_rate_limit(request: Request) -> None:
    redis = request.app.state.redis
    ip = request.client.host
    key = f"rate:ingest:{ip}"
    try:
        count = await redis.incr(key)
        if count == 1:
            # Set TTL only on first hit so the window is not extended by subsequent requests.
            await redis.expire(key, 60)
    except Exception as exc:
        # Redis failure: allow the request through rather than blocking legitimate traffic.
        logger.warning("rate limit check failed: %s", exc)
        return
    if count > 60:
        raise HTTPException(
            status_code=429,
            detail="Too many requests",
            headers={"Retry-After": "60"},
        )
