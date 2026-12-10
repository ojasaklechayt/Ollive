from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from llm_sdk.events import InferenceEvent
from ollive_persistence.inference_logs import insert_inference_log as persist_inference_log


async def insert_inference_log(
    sessions: async_sessionmaker[AsyncSession],
    event: InferenceEvent,
    input_preview: str,
    output_preview: str,
    redacted: bool,
    redaction_types: list[str],
) -> None:
    redacted_event = event.model_copy(update={
        "input_preview": input_preview,
        "output_preview": output_preview,
    })
    async with sessions.begin() as db:
        await persist_inference_log(
            db,
            redacted_event,
            redacted=redacted,
            redaction_types=redaction_types,
        )
