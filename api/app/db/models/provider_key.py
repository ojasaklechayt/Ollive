from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.engine import Base


class ProviderKey(Base):
    """Stores one API key per LLM provider (Gemini, OpenAI, Anthropic).

    The key is stored as plaintext — this is a known limitation documented in
    PHASE_1.md.  Encryption at rest is deferred to a later phase.
    `key_hint` holds the last four characters of the raw key so the UI can
    show `...abcd` without exposing the full secret.
    """

    __tablename__ = "provider_keys"

    provider: Mapped[str] = mapped_column(String(50), primary_key=True)
    api_key: Mapped[str] = mapped_column(Text, nullable=False)
    key_hint: Mapped[str] = mapped_column(String(20), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
    )
    last_used_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
