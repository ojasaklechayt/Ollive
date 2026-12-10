import uuid
from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, Index, Integer, Text, false, func
from sqlalchemy.dialects.postgresql import ARRAY, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.engine import Base


class InferenceLog(Base):
    """A recorded LLM inference event."""

    __tablename__ = "inference_logs"

    event_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    conversation_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    message_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    provider: Mapped[str] = mapped_column(Text)
    model: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(
        Text,
        CheckConstraint(
            "status IN ('success','error','cancelled')", name="inference_logs_status_check"
        ),
    )
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    latency_ms: Mapped[int] = mapped_column(Integer)
    ttft_ms: Mapped[int | None] = mapped_column(Integer)
    prompt_tokens: Mapped[int | None] = mapped_column(Integer)
    completion_tokens: Mapped[int | None] = mapped_column(Integer)
    total_tokens: Mapped[int | None] = mapped_column(Integer)
    error_type: Mapped[str | None] = mapped_column(Text)
    error_message: Mapped[str | None] = mapped_column(Text)
    input_preview: Mapped[str] = mapped_column(Text)
    output_preview: Mapped[str] = mapped_column(Text)
    sdk_version: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    redacted: Mapped[bool] = mapped_column(Boolean, server_default=false())
    redaction_types: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default="{}")


Index("ix_inference_logs_created_at", InferenceLog.created_at.desc())
Index("ix_inference_logs_conversation_id", InferenceLog.conversation_id)
Index(
    "ix_inference_logs_provider_model_started",
    InferenceLog.provider,
    InferenceLog.model,
    InferenceLog.started_at.desc(),
)
Index(
    "ix_inference_logs_status_non_success",
    InferenceLog.status,
    postgresql_where=InferenceLog.status != "success",
)
