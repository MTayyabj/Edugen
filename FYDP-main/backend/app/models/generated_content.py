"""User-owned generated lessons and durable generation-job state."""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, JSON, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

JSON_DOCUMENT = JSON().with_variant(JSONB(), "postgresql")


class GeneratedLesson(Base):
    __tablename__ = "generated_lessons"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    topic_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("math_topics.id", ondelete="SET NULL"), nullable=True, index=True)
    unit_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("math_units.id", ondelete="SET NULL"), nullable=True, index=True)
    topic: Mapped[str] = mapped_column(String(240))
    difficulty: Mapped[str] = mapped_column(String(16))
    preference_snapshot: Mapped[dict] = mapped_column(JSON_DOCUMENT)
    generated_content: Mapped[dict] = mapped_column(JSON_DOCUMENT)
    retrieval_trace: Mapped[dict] = mapped_column(JSON_DOCUMENT, default=dict)
    retrieved_node_ids: Mapped[list] = mapped_column(JSON_DOCUMENT, default=list)
    retrieved_chunk_ids: Mapped[list] = mapped_column(JSON_DOCUMENT, default=list)
    model_name: Mapped[str] = mapped_column(String(200))
    embedding_model: Mapped[str] = mapped_column(String(200))
    prompt_version: Mapped[str] = mapped_column(String(40))
    generation_strategy: Mapped[str] = mapped_column(String(40), default="kg-rag")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class GenerationJob(Base):
    __tablename__ = "generation_jobs"
    __table_args__ = (
        Index("ix_generation_jobs_user_created", "user_id", "created_at"),
        CheckConstraint("status IN ('queued', 'processing', 'completed', 'failed')", name="ck_generation_jobs_status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(16), default="queued", index=True)
    request_preferences: Mapped[dict] = mapped_column(JSON_DOCUMENT)
    lesson_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("generated_lessons.id", ondelete="SET NULL"), nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(80), nullable=True)
    error_detail: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
