"""Ensure the imported book corpus supports pgvector similarity search."""

from alembic import op
from sqlalchemy import inspect

from app.core.config import settings


revision = "0008_books_embedding_search"
down_revision = "0007_bge_base_embeddings"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return

    if "books_embeddings" not in inspect(bind).get_table_names():
        op.execute(f"""
            CREATE TABLE books_embeddings (
                id SERIAL PRIMARY KEY,
                chunk_text TEXT NOT NULL,
                image_path TEXT NULL,
                metadata JSONB NULL,
                embedding vector({settings.embedding_dimensions}) NULL
            )
        """)
    op.execute("CREATE INDEX IF NOT EXISTS ix_books_embeddings_embedding_hnsw ON books_embeddings USING hnsw (embedding vector_cosine_ops) WITH (m = 16, ef_construction = 64)")


def downgrade():
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("DROP INDEX IF EXISTS ix_books_embeddings_embedding_hnsw")
