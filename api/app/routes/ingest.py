from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.deps import get_db
from app.db.repositories import inference_logs as logs_repo
from llm_sdk.events import InferenceEvent

router = APIRouter(tags=["ingest"])


@router.post("/ingest", status_code=204)
async def ingest_event(event: InferenceEvent, db: AsyncSession = Depends(get_db)):
    event = event.model_copy(update={
        "input_preview": event.input_preview[:500],
        "output_preview": event.output_preview[:500],
    })
    await logs_repo.upsert_inference_log(db, event)
    await db.commit()
