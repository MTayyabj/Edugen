"""Add approved knowledge graph, pgvector retrieval, and generated lessons."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from app.core.config import settings
from app.db.vector import EmbeddingVector


revision = "0004_kg_rag_content"
down_revision = "0003_remove_shop"
branch_labels = None
depends_on = None

uuid_type = postgresql.UUID(as_uuid=True)
json_type = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade():
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        # This enables the extension only when the server already has its files installed.
        op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    op.create_table(
        "content_documents",
        sa.Column("id", uuid_type, primary_key=True),
        sa.Column("title", sa.String(240), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("source_type", sa.String(32), nullable=False),
        sa.Column("source_reference", sa.String(500), nullable=False),
        sa.Column("metadata", json_type, nullable=False, server_default=sa.text("'{}'")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )

    op.create_table(
        "content_chunks",
        sa.Column("id", uuid_type, primary_key=True),
        sa.Column("document_id", uuid_type, sa.ForeignKey("content_documents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("chunk_index", sa.Integer(), nullable=False),
        sa.Column("page_number", sa.Integer(), nullable=True),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("embedding", EmbeddingVector(settings.embedding_dimensions), nullable=True),
        sa.Column("embedding_model", sa.String(200), nullable=True),
        sa.Column("metadata", json_type, nullable=False, server_default=sa.text("'{}'")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("document_id", "chunk_index", name="uq_content_chunk_document_index"),
    )
    op.create_index("ix_content_chunks_document_id", "content_chunks", ["document_id"])
    op.create_index("ix_content_chunks_embedding_model", "content_chunks", ["embedding_model"])

    op.create_table(
        "knowledge_graph_nodes",
        sa.Column("id", uuid_type, primary_key=True),
        sa.Column("name", sa.String(240), nullable=False),
        sa.Column("normalized_name", sa.String(260), nullable=False),
        sa.Column("entity_type", sa.String(80), nullable=False, server_default="mathematical_concept"),
        sa.Column("context", sa.Text(), nullable=False, server_default=""),
        sa.Column("source_document_id", uuid_type, sa.ForeignKey("content_documents.id", ondelete="SET NULL"), nullable=True),
        sa.Column("source_chunk_id", uuid_type, sa.ForeignKey("content_chunks.id", ondelete="SET NULL"), nullable=True),
        sa.Column("embedding", EmbeddingVector(settings.embedding_dimensions), nullable=True),
        sa.Column("embedding_model", sa.String(200), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_knowledge_graph_nodes_normalized_name", "knowledge_graph_nodes", ["normalized_name"], unique=True)
    op.create_index("ix_knowledge_graph_nodes_embedding_model", "knowledge_graph_nodes", ["embedding_model"])

    op.create_table(
        "extracted_triples",
        sa.Column("id", uuid_type, primary_key=True),
        sa.Column("entity1", sa.String(240), nullable=False),
        sa.Column("entity1_type", sa.String(80), nullable=False, server_default="mathematical_concept"),
        sa.Column("relationship", sa.String(120), nullable=False),
        sa.Column("entity2", sa.String(240), nullable=False),
        sa.Column("entity2_type", sa.String(80), nullable=False, server_default="mathematical_concept"),
        sa.Column("context", sa.Text(), nullable=False, server_default=""),
        sa.Column("source_chunk_id", uuid_type, sa.ForeignKey("content_chunks.id", ondelete="CASCADE"), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="pending"),
        sa.Column("reviewed_by", uuid_type, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reviewer_notes", sa.Text(), nullable=False, server_default=""),
        sa.Column("review_scores", json_type, nullable=False, server_default=sa.text("'{}'")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("status IN ('pending', 'approved', 'rejected')", name="ck_extracted_triples_status"),
    )
    op.create_index("ix_extracted_triples_source_chunk_id", "extracted_triples", ["source_chunk_id"])
    op.create_index("ix_extracted_triples_status", "extracted_triples", ["status"])
    op.create_index("ix_extracted_triples_status_created", "extracted_triples", ["status", "created_at"])

    op.create_table(
        "knowledge_graph_relationships",
        sa.Column("id", uuid_type, primary_key=True),
        sa.Column("source_node_id", uuid_type, sa.ForeignKey("knowledge_graph_nodes.id", ondelete="CASCADE"), nullable=False),
        sa.Column("target_node_id", uuid_type, sa.ForeignKey("knowledge_graph_nodes.id", ondelete="CASCADE"), nullable=False),
        sa.Column("relationship_type", sa.String(120), nullable=False),
        sa.Column("source_document_id", uuid_type, sa.ForeignKey("content_documents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("source_chunk_id", uuid_type, sa.ForeignKey("content_chunks.id", ondelete="CASCADE"), nullable=False),
        sa.Column("validation_status", sa.String(16), nullable=False, server_default="approved"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("source_node_id", "target_node_id", "relationship_type", "source_chunk_id", name="uq_kg_relationship_provenance"),
        sa.CheckConstraint("validation_status = 'approved'", name="ck_kg_relationship_approved_only"),
    )
    op.create_index("ix_knowledge_graph_relationships_source_node_id", "knowledge_graph_relationships", ["source_node_id"])
    op.create_index("ix_knowledge_graph_relationships_target_node_id", "knowledge_graph_relationships", ["target_node_id"])
    op.create_index("ix_knowledge_graph_relationships_source_document_id", "knowledge_graph_relationships", ["source_document_id"])
    op.create_index("ix_knowledge_graph_relationships_source_chunk_id", "knowledge_graph_relationships", ["source_chunk_id"])

    op.create_table(
        "generated_lessons",
        sa.Column("id", uuid_type, primary_key=True),
        sa.Column("user_id", uuid_type, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("topic", sa.String(240), nullable=False),
        sa.Column("difficulty", sa.String(16), nullable=False),
        sa.Column("preference_snapshot", json_type, nullable=False),
        sa.Column("generated_content", json_type, nullable=False),
        sa.Column("retrieval_trace", json_type, nullable=False, server_default=sa.text("'{}'")),
        sa.Column("retrieved_node_ids", json_type, nullable=False, server_default=sa.text("'[]'")),
        sa.Column("retrieved_chunk_ids", json_type, nullable=False, server_default=sa.text("'[]'")),
        sa.Column("model_name", sa.String(200), nullable=False),
        sa.Column("embedding_model", sa.String(200), nullable=False),
        sa.Column("prompt_version", sa.String(40), nullable=False),
        sa.Column("generation_strategy", sa.String(40), nullable=False, server_default="kg-rag"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_generated_lessons_user_id", "generated_lessons", ["user_id"])

    op.create_table(
        "generation_jobs",
        sa.Column("id", uuid_type, primary_key=True),
        sa.Column("user_id", uuid_type, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="queued"),
        sa.Column("request_preferences", json_type, nullable=False),
        sa.Column("lesson_id", uuid_type, sa.ForeignKey("generated_lessons.id", ondelete="SET NULL"), nullable=True),
        sa.Column("error_code", sa.String(80), nullable=True),
        sa.Column("error_detail", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("status IN ('queued', 'processing', 'completed', 'failed')", name="ck_generation_jobs_status"),
    )
    op.create_index("ix_generation_jobs_user_id", "generation_jobs", ["user_id"])
    op.create_index("ix_generation_jobs_status", "generation_jobs", ["status"])
    op.create_index("ix_generation_jobs_user_created", "generation_jobs", ["user_id", "created_at"])

    if bind.dialect.name == "postgresql":
        op.execute("CREATE INDEX ix_content_chunks_embedding_hnsw ON content_chunks USING hnsw (embedding vector_cosine_ops) WITH (m = 16, ef_construction = 64)")
        op.execute("CREATE INDEX ix_knowledge_graph_nodes_embedding_hnsw ON knowledge_graph_nodes USING hnsw (embedding vector_cosine_ops) WITH (m = 16, ef_construction = 64)")


def downgrade():
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("DROP INDEX IF EXISTS ix_knowledge_graph_nodes_embedding_hnsw")
        op.execute("DROP INDEX IF EXISTS ix_content_chunks_embedding_hnsw")
    op.drop_table("generation_jobs")
    op.drop_table("generated_lessons")
    op.drop_table("knowledge_graph_relationships")
    op.drop_table("extracted_triples")
    op.drop_table("knowledge_graph_nodes")
    op.drop_table("content_chunks")
    op.drop_table("content_documents")
    # Keep the shared extension installed for other applications using this database.
