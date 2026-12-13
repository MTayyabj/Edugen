"""Uploaded mathematics material and the expert-reviewed knowledge graph."""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, JSON, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.config import settings
from app.db.base import Base
from app.db.vector import EmbeddingVector

JSON_DOCUMENT = JSON().with_variant(JSONB(), "postgresql")


class ContentDocument(Base):
    __tablename__ = "content_documents"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    title: Mapped[str] = mapped_column(String(240))
    description: Mapped[str] = mapped_column(Text, default="")
    source_type: Mapped[str] = mapped_column(String(32))
    source_reference: Mapped[str] = mapped_column(String(500))
    document_metadata: Mapped[dict] = mapped_column("metadata", JSON_DOCUMENT, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ContentChunk(Base):
    __tablename__ = "content_chunks"
    __table_args__ = (
        UniqueConstraint("document_id", "chunk_index", name="uq_content_chunk_document_index"),
        Index("ix_content_chunks_embedding_model", "embedding_model"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("content_documents.id", ondelete="CASCADE"), index=True)
    chunk_index: Mapped[int] = mapped_column(Integer)
    page_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    content: Mapped[str] = mapped_column(Text)
    embedding: Mapped[list[float] | None] = mapped_column(EmbeddingVector(settings.embedding_dimensions), nullable=True)
    embedding_model: Mapped[str | None] = mapped_column(String(200), nullable=True)
    chunk_metadata: Mapped[dict] = mapped_column("metadata", JSON_DOCUMENT, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class BooksEmbeddingChunk(Base):
    """Pre-embedded textbook corpus imported into books_embeddings."""

    __tablename__ = "books_embeddings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    chunk_text: Mapped[str] = mapped_column(Text)
    image_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    chunk_metadata: Mapped[dict | None] = mapped_column("metadata", JSON_DOCUMENT, nullable=True)
    embedding: Mapped[list[float] | None] = mapped_column(EmbeddingVector(settings.embedding_dimensions), nullable=True)


class KnowledgeGraphNode(Base):
    __tablename__ = "knowledge_graph_nodes"
    __table_args__ = (Index("ix_knowledge_graph_nodes_embedding_model", "embedding_model"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(240))
    normalized_name: Mapped[str] = mapped_column(String(260), unique=True, index=True)
    entity_type: Mapped[str] = mapped_column(String(80), default="mathematical_concept")
    context: Mapped[str] = mapped_column(Text, default="")
    source_document_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("content_documents.id", ondelete="SET NULL"), nullable=True)
    source_chunk_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("content_chunks.id", ondelete="SET NULL"), nullable=True)
    embedding: Mapped[list[float] | None] = mapped_column(EmbeddingVector(settings.embedding_dimensions), nullable=True)
    embedding_model: Mapped[str | None] = mapped_column(String(200), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ExtractedTriple(Base):
    __tablename__ = "extracted_triples"
    __table_args__ = (
        CheckConstraint("status IN ('pending', 'approved', 'rejected')", name="ck_extracted_triples_status"),
        Index("ix_extracted_triples_status_created", "status", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    entity1: Mapped[str] = mapped_column(String(240))
    entity1_type: Mapped[str] = mapped_column(String(80), default="mathematical_concept")
    relationship: Mapped[str] = mapped_column(String(120))
    entity2: Mapped[str] = mapped_column(String(240))
    entity2_type: Mapped[str] = mapped_column(String(80), default="mathematical_concept")
    context: Mapped[str] = mapped_column(Text, default="")
    source_chunk_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("content_chunks.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(16), default="pending", index=True)
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reviewer_notes: Mapped[str] = mapped_column(Text, default="")
    review_scores: Mapped[dict] = mapped_column(JSON_DOCUMENT, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class KnowledgeGraphRelationship(Base):
    __tablename__ = "knowledge_graph_relationships"
    __table_args__ = (
        UniqueConstraint("source_node_id", "target_node_id", "relationship_type", "source_chunk_id", name="uq_kg_relationship_provenance"),
        CheckConstraint("validation_status = 'approved'", name="ck_kg_relationship_approved_only"),
        Index("ix_knowledge_graph_relationships_source_node_id", "source_node_id"),
        Index("ix_knowledge_graph_relationships_target_node_id", "target_node_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    source_node_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("knowledge_graph_nodes.id", ondelete="CASCADE"))
    target_node_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("knowledge_graph_nodes.id", ondelete="CASCADE"))
    relationship_type: Mapped[str] = mapped_column(String(120))
    source_document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("content_documents.id", ondelete="CASCADE"), index=True)
    source_chunk_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("content_chunks.id", ondelete="CASCADE"), index=True)
    validation_status: Mapped[str] = mapped_column(String(16), default="approved")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
