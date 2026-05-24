from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel

Status = Literal["success", "error", "cancelled"]


class TokenUsage(BaseModel):
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_tokens: int | None = None


class InferenceEvent(BaseModel):
    event_id: UUID
    conversation_id: UUID
    message_id: UUID
    provider: str
    model: str
    status: Status
    started_at: datetime
    ended_at: datetime
    latency_ms: int
    ttft_ms: int | None = None
    usage: TokenUsage | None = None
    error_type: str | None = None
    error_message: str | None = None
    input_preview: str
    output_preview: str
    sdk_version: str
