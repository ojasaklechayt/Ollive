"""add inference_logs table

Revision ID: 0002
Revises: 0001
Create Date: 2026-05-23 00:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002"
down_revision: Union[str, None] = "0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "inference_logs",
        sa.Column("event_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("conversation_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("message_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("provider", sa.Text(), nullable=False),
        sa.Column("model", sa.Text(), nullable=False),
        sa.Column(
            "status",
            sa.Text(),
            sa.CheckConstraint("status IN ('success','error','cancelled')", name="inference_logs_status_check"),
            nullable=False,
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("latency_ms", sa.Integer(), nullable=False),
        sa.Column("ttft_ms", sa.Integer(), nullable=True),
        sa.Column("prompt_tokens", sa.Integer(), nullable=True),
        sa.Column("completion_tokens", sa.Integer(), nullable=True),
        sa.Column("total_tokens", sa.Integer(), nullable=True),
        sa.Column("error_type", sa.Text(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("input_preview", sa.Text(), nullable=False),
        sa.Column("output_preview", sa.Text(), nullable=False),
        sa.Column("sdk_version", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("event_id"),
    )
    op.create_index("ix_inference_logs_created_at", "inference_logs", ["created_at"], postgresql_using="btree", postgresql_ops={"created_at": "DESC"})
    op.create_index("ix_inference_logs_conversation_id", "inference_logs", ["conversation_id"])
    op.create_index("ix_inference_logs_provider_model_started", "inference_logs", ["provider", "model", "started_at"], postgresql_ops={"started_at": "DESC"})
    op.create_index(
        "ix_inference_logs_status_non_success",
        "inference_logs",
        ["status"],
        postgresql_where=sa.text("status <> 'success'"),
    )


def downgrade() -> None:
    op.drop_index("ix_inference_logs_status_non_success", table_name="inference_logs")
    op.drop_index("ix_inference_logs_provider_model_started", table_name="inference_logs")
    op.drop_index("ix_inference_logs_conversation_id", table_name="inference_logs")
    op.drop_index("ix_inference_logs_created_at", table_name="inference_logs")
    op.drop_table("inference_logs")
