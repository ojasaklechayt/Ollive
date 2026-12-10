import asyncio
import logging
import socket

import redis.asyncio as aioredis
from pydantic import ValidationError
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from llm_sdk.events import InferenceEvent
from worker.config import settings
from worker.db import insert_inference_log
from worker.redaction import redact

logger = logging.getLogger(__name__)

STREAM = "stream:inference"
DEAD_LETTER = "stream:inference:dead"
GROUP = "ingestion-workers"
CONSUMER = f"worker-{socket.gethostname()}"
IDLE_THRESHOLD_MS = 60_000


async def _process(
    r: aioredis.Redis,
    sessions: async_sessionmaker[AsyncSession],
    msg_id: str,
    fields: dict[str, str],
) -> None:
    raw = fields.get("event", "")
    try:
        event = InferenceEvent.model_validate_json(raw)
    except (ValidationError, ValueError) as exc:
        logger.error("Parse error msg_id=%s: %s", msg_id, exc)
        await r.xadd(DEAD_LETTER, {"msg_id": msg_id, "raw": raw[:2000], "error": str(exc)})
        await r.xack(STREAM, GROUP, msg_id)
        return

    input_text, input_types = redact(event.input_preview[:500])
    output_text, output_types = redact(event.output_preview[:500])
    redaction_types = list(set(input_types + output_types))
    redacted = bool(redaction_types)

    try:
        await insert_inference_log(
            sessions, event, input_text, output_text, redacted, redaction_types
        )
    except Exception as exc:
        logger.error("DB insert failed event_id=%s: %s", event.event_id, exc)
        return  # do not ACK — XAUTOCLAIM will redeliver after idle threshold

    await r.xack(STREAM, GROUP, msg_id)
    logger.debug("Processed event_id=%s redacted=%s", event.event_id, redacted)


async def _consume(
    r: aioredis.Redis, sessions: async_sessionmaker[AsyncSession]
) -> None:
    try:
        await r.xgroup_create(STREAM, GROUP, id="$", mkstream=True)
        logger.info("Created consumer group %s on %s", GROUP, STREAM)
    except aioredis.ResponseError as exc:
        if "BUSYGROUP" not in str(exc):
            raise

    logger.info("Listening on stream %s", STREAM)

    while True:
        # Reclaim messages stuck for > IDLE_THRESHOLD_MS (e.g. a prior worker crashed mid-insert)
        try:
            result = await r.xautoclaim(
                STREAM, GROUP, CONSUMER,
                min_idle_time=IDLE_THRESHOLD_MS,
                start_id="0-0",
                count=10,
            )
            stuck = result[1] if result else []
            for msg_id, fields in stuck:
                logger.warning("Reclaiming stuck message id=%s", msg_id)
                await _process(r, sessions, msg_id, fields)
        except Exception as exc:
            logger.warning("xautoclaim error: %s", exc)

        # Read new messages (block up to 2 s so the loop stays responsive)
        try:
            results = await r.xreadgroup(
                GROUP, CONSUMER,
                streams={STREAM: ">"},
                count=10,
                block=2000,
            )
        except Exception as exc:
            logger.error("xreadgroup error: %s", exc)
            await asyncio.sleep(1)
            continue

        if not results:
            continue

        for _stream_name, messages in results:
            for msg_id, fields in messages:
                await _process(r, sessions, msg_id, fields)


async def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    logger.info("Starting ingestion worker consumer=%s", CONSUMER)

    database_url = make_url(settings.database_url)
    if database_url.drivername in {"postgres", "postgresql"}:
        database_url = database_url.set(drivername="postgresql+asyncpg")
    engine = create_async_engine(database_url, hide_parameters=True)
    sessions = async_sessionmaker(engine)
    try:
        async with engine.connect():
            pass  # Check database connectivity before consuming events.
        async with aioredis.from_url(settings.redis_url, decode_responses=True) as r:
            await _consume(r, sessions)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
