from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.deps import get_db
from app.db.repositories import inference_logs as logs_repo
from app.security import check_body_size, check_rate_limit, verify_ingest_token
from llm_sdk.events import InferenceEvent

router = APIRouter(tags=["ingest"])


@router.post("/ingest", status_code=204)
async def ingest_event(
    event: InferenceEvent,
    _size: None = Depends(check_body_size),
    _auth: None = Depends(verify_ingest_token),
    _rate: None = Depends(check_rate_limit),
    db: AsyncSession = Depends(get_db),
):
    event = event.model_copy(update={
        "input_preview": event.input_preview[:500],
        "output_preview": event.output_preview[:500],
    })
    await logs_repo.upsert_inference_log(db, event)
    await db.commit()
