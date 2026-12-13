"""Re-embed stored source chunks and knowledge graph nodes with the configured model."""

from app.ai.providers import get_embedding_provider
from app.core.config import settings
from app.db.session import SessionLocal
from app.models.knowledge import ContentChunk, KnowledgeGraphNode


def main() -> None:
    embeddings = get_embedding_provider()
    if settings.embedding_provider != "local":
        raise SystemExit("Set EMBEDDING_PROVIDER=local before re-embedding the knowledge base")

    with SessionLocal() as db:
        for model in (ContentChunk, KnowledgeGraphNode):
            last_id = None
            while True:
                query = db.query(model).order_by(model.id).limit(settings.embedding_batch_size)
                if last_id is not None:
                    query = query.filter(model.id > last_id)
                rows = query.all()
                if not rows:
                    break
                texts = [row.content if isinstance(row, ContentChunk) else f"{row.name}. {row.context}" for row in rows]
                vectors = embeddings.embed(texts)
                if len(vectors) != len(rows):
                    raise RuntimeError("Embedding provider returned an incomplete batch")
                for row, vector in zip(rows, vectors):
                    if len(vector) != settings.embedding_dimensions:
                        raise RuntimeError("Embedding dimensions do not match EMBEDDING_DIMENSIONS")
                    row.embedding = vector
                    row.embedding_model = embeddings.model_name
                last_id = rows[-1].id
                db.commit()
                print(f"Embedded {model.__name__}: {last_id}")


if __name__ == "__main__":
    main()
