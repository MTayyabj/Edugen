"""Resize pgvector columns for BGE base and invalidate old model vectors."""

from alembic import op

from app.core.config import settings
from app.db.vector import EmbeddingVector


revision = "0007_bge_base_embeddings"
down_revision = "0006_learn_catalog"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    old_dimensions = 384
    new_dimensions = settings.embedding_dimensions
    if new_dimensions == old_dimensions:
        raise ValueError("BGE base embeddings require EMBEDDING_DIMENSIONS=768")
    op.execute("DROP INDEX IF EXISTS ix_content_chunks_embedding_hnsw")
    op.execute("DROP INDEX IF EXISTS ix_knowledge_graph_nodes_embedding_hnsw")
    op.execute("UPDATE content_chunks SET embedding = NULL, embedding_model = NULL")
    op.execute("UPDATE knowledge_graph_nodes SET embedding = NULL, embedding_model = NULL")
    op.alter_column(
        "content_chunks", "embedding", type_=EmbeddingVector(new_dimensions),
        postgresql_using=f"NULL::vector({new_dimensions})",
    )
    op.alter_column(
        "knowledge_graph_nodes", "embedding", type_=EmbeddingVector(new_dimensions),
        postgresql_using=f"NULL::vector({new_dimensions})",
    )
    op.execute("CREATE INDEX ix_content_chunks_embedding_hnsw ON content_chunks USING hnsw (embedding vector_cosine_ops) WITH (m = 16, ef_construction = 64)")
    op.execute("CREATE INDEX ix_knowledge_graph_nodes_embedding_hnsw ON knowledge_graph_nodes USING hnsw (embedding vector_cosine_ops) WITH (m = 16, ef_construction = 64)")


def downgrade():
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    old_dimensions = 384
    op.execute("DROP INDEX IF EXISTS ix_content_chunks_embedding_hnsw")
    op.execute("DROP INDEX IF EXISTS ix_knowledge_graph_nodes_embedding_hnsw")
    op.execute("UPDATE content_chunks SET embedding = NULL, embedding_model = NULL")
    op.execute("UPDATE knowledge_graph_nodes SET embedding = NULL, embedding_model = NULL")
    op.alter_column("content_chunks", "embedding", type_=EmbeddingVector(old_dimensions), postgresql_using="NULL::vector(384)")
    op.alter_column("knowledge_graph_nodes", "embedding", type_=EmbeddingVector(old_dimensions), postgresql_using="NULL::vector(384)")
    op.execute("CREATE INDEX ix_content_chunks_embedding_hnsw ON content_chunks USING hnsw (embedding vector_cosine_ops) WITH (m = 16, ef_construction = 64)")
    op.execute("CREATE INDEX ix_knowledge_graph_nodes_embedding_hnsw ON knowledge_graph_nodes USING hnsw (embedding vector_cosine_ops) WITH (m = 16, ef_construction = 64)")
