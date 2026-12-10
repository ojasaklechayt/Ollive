from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.deps import get_db
from app.usecases import metrics as uc

router = APIRouter(prefix="/metrics", tags=["metrics"])


@router.get("/summary")
async def metrics_summary(
    window: str = Query("1h", pattern="^(1h|6h|24h|7d)$"),
    group_by: str = Query("model", pattern="^(model|provider)$"),
    db: AsyncSession = Depends(get_db),
):
    return await uc.get_metrics_summary(db, window, group_by)
