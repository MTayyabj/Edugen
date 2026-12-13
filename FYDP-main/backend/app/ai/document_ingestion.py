"""Document text extraction, approximate token chunking, and review-gated KG ingestion."""

from __future__ import annotations

import math
import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from typing import Any, Iterable
from uuid import UUID

from sqlalchemy import delete, select, text
from sqlalchemy.orm import Session

from app.ai.content_schemas import TripleExtractionResponse
from app.ai.prompts import build_triple_extraction_prompt
from app.ai.providers import EmbeddingProvider, LLMProvider, get_embedding_provider, get_llm_provider
from app.core.config import settings
from app.models import ContentChunk, ContentDocument, ExtractedTriple, KnowledgeGraphNode, KnowledgeGraphRelationship

TOKEN_PATTERN = re.compile(r"\w+|[^\w\s]", re.UNICODE)


class DocumentProcessingError(ValueError):
    pass


@dataclass
class TextChunk:
    content: str
    chunk_index: int
    page_number: int | None
    metadata: dict


def extract_document_pages(filename: str, data: bytes) -> list[tuple[str, int | None]]:
    extension = Path(filename).suffix.casefold()
    if extension == ".pdf":
        try:
            from pypdf import PdfReader
        except ImportError as exc:
            raise DocumentProcessingError("PDF support requires the pypdf package") from exc
        try:
            reader = PdfReader(BytesIO(data))
            return [(page.extract_text() or "", index + 1) for index, page in enumerate(reader.pages)]
        except Exception as exc:
            raise DocumentProcessingError("The supplied PDF could not be read") from exc
    if extension not in {".txt", ".md", ".rst", ".csv"}:
        raise DocumentProcessingError("Supported document types are PDF, TXT, Markdown, RST, and CSV")
    try:
        return [(data.decode("utf-8-sig"), None)]
    except UnicodeDecodeError as exc:
        raise DocumentProcessingError("Text documents must use UTF-8 encoding") from exc


def chunk_pages(pages: Iterable[tuple[str, int | None]], *, max_tokens: int = 1000, overlap: int = 100) -> list[TextChunk]:
    """Split by an approximate word/punctuation token count without a model tokenizer."""
    if max_tokens < 1 or overlap < 0 or overlap >= max_tokens:
        raise ValueError("Chunk size must be positive and overlap must be smaller than chunk size")
    page_list = [(text, page) for text, page in pages if text and text.strip()]
    combined_parts: list[str] = []
    page_ranges: list[tuple[int, int, int | None]] = []
    offset = 0
    for index, (text, page) in enumerate(page_list):
        if index:
            combined_parts.append("\n")
            offset += 1
        start = offset
        combined_parts.append(text)
        offset += len(text)
        page_ranges.append((start, offset, page))
    combined = "".join(combined_parts)
    matches = list(TOKEN_PATTERN.finditer(combined))
    chunks: list[TextChunk] = []
    token_start = 0
    while token_start < len(matches):
        token_end = min(token_start + max_tokens, len(matches))
        char_start = matches[token_start].start()
        char_end = matches[token_end - 1].end()
        pages_used = [page for start, end, page in page_ranges if start < char_end and end > char_start]
        non_null_pages = [page for page in pages_used if page is not None]
        chunks.append(TextChunk(
            content=combined[char_start:char_end],
            chunk_index=len(chunks),
            page_number=non_null_pages[0] if non_null_pages else None,
            metadata={"approximate_token_count": token_end - token_start, "source_pages": non_null_pages},
        ))
        if token_end == len(matches):
            break
        token_start = token_end - overlap
    return chunks


def chunk_text(text: str, *, max_tokens: int = 1000, overlap: int = 100) -> list[TextChunk]:
    return chunk_pages([(text, None)], max_tokens=max_tokens, overlap=overlap)


def normalize_entity(name: str) -> str:
    decomposed = unicodedata.normalize("NFKD", name.casefold())
    ascii_text = "".join(char for char in decomposed if not unicodedata.combining(char))
    return " ".join(re.findall(r"[a-z0-9]+", ascii_text))


def _validate_vector(vector: list[float], dimensions: int) -> list[float]:
    if len(vector) != dimensions:
        raise ValueError(f"Embedding vector must contain exactly {dimensions} values")
    normalized = [float(value) for value in vector]
    if not all(math.isfinite(value) for value in normalized):
        raise ValueError("Embedding vector values must all be finite numbers")
    return normalized


def _extract_triples_for_chunks(
    db: Session,
    chunks: list[TextChunk],
    chunk_rows: list[ContentChunk],
    llm: LLMProvider,
) -> int:
    """Use the existing review-gated triple extraction path for stored chunks."""
    triple_count = 0
    for chunk, chunk_row in zip(chunks, chunk_rows):
        extraction = llm.generate_structured(
            build_triple_extraction_prompt(chunk.content), TripleExtractionResponse,
            mock_value={"triples": []},
        )
        seen: set[tuple[str, str, str]] = set()
        for triple in extraction.triples:
            normalized = (normalize_entity(triple.entity1), normalize_entity(triple.relationship), normalize_entity(triple.entity2))
            if not all(normalized) or normalized[0] == normalized[2] or normalized in seen:
                continue
            seen.add(normalized)
            db.add(ExtractedTriple(
                entity1=triple.entity1.strip(), entity1_type=triple.entity1_type.strip() or "mathematical_concept",
                relationship=triple.relationship.strip(), entity2=triple.entity2.strip(),
                entity2_type=triple.entity2_type.strip() or "mathematical_concept", context=triple.context.strip(),
                source_chunk_id=chunk_row.id, status="pending",
            ))
            triple_count += 1
    return triple_count


def ingest_document(
    db: Session,
    *,
    title: str,
    description: str,
    filename: str,
    data: bytes,
    llm: LLMProvider | None = None,
    embeddings: EmbeddingProvider | None = None,
) -> tuple[ContentDocument, int, int]:
    llm = llm or get_llm_provider()
    embeddings = embeddings or get_embedding_provider()
    pages = extract_document_pages(filename, data)
    chunks = chunk_pages(pages, max_tokens=settings.document_chunk_tokens, overlap=settings.document_chunk_overlap)
    if not chunks:
        raise DocumentProcessingError("The supplied document did not contain extractable text")

    document = ContentDocument(
        title=title.strip(), description=description.strip(), source_type=Path(filename).suffix.lstrip(".").casefold(),
        source_reference=filename[:500], document_metadata={"filename": filename, "page_count": len(pages)},
    )
    db.add(document)
    db.flush()
    vectors = embeddings.embed([chunk.content for chunk in chunks])
    if len(vectors) != len(chunks):
        raise ValueError("Embedding provider returned an incomplete result")

    chunk_rows: list[ContentChunk] = []
    for chunk, vector in zip(chunks, vectors):
        row = ContentChunk(
            document_id=document.id, chunk_index=chunk.chunk_index, page_number=chunk.page_number,
            content=chunk.content, embedding=_validate_vector(vector, settings.embedding_dimensions),
            embedding_model=embeddings.model_name, chunk_metadata=chunk.metadata,
        )
        db.add(row)
        chunk_rows.append(row)
    db.flush()

    triple_count = _extract_triples_for_chunks(db, chunks, chunk_rows, llm)
    db.commit()
    db.refresh(document)
    return document, len(chunks), triple_count


def ingest_precomputed_chunk_batch(
    db: Session,
    *,
    document_key: str,
    title: str,
    description: str,
    filename: str,
    document_metadata: dict[str, Any],
    embedding_model: str,
    chunks: list[dict[str, Any]],
    final_batch: bool,
    total_chunks: int | None,
    llm: LLMProvider | None = None,
    embeddings: EmbeddingProvider | None = None,
) -> tuple[ContentDocument, int, int, bool]:
    """Import Colab chunks using existing tables and triple extraction without new schema."""
    llm = llm or get_llm_provider()
    embeddings = embeddings or get_embedding_provider()
    if embedding_model != embeddings.model_name:
        raise DocumentProcessingError("Precomputed embeddings must use the backend's configured embedding model")

    bind = db.get_bind()
    if bind.dialect.name == "postgresql":
        db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:lock_key))"), {"lock_key": f"colab-ingest:{document_key}"})

    document = db.scalar(
        select(ContentDocument)
        .where(ContentDocument.document_metadata["colab_document_key"].as_string() == document_key)
        .order_by(ContentDocument.created_at)
        .limit(1)
        .with_for_update()
    )
    metadata = dict(document_metadata or {})
    metadata.update({
        "colab_document_key": document_key,
        "source_filename": filename,
        "embedding_model": embedding_model,
        "ingestion_status": "processing",
        "ingestion_complete": False,
    })
    if document is None:
        document = ContentDocument(
            title=title.strip(), description=description.strip(),
            source_type=Path(filename).suffix.lstrip(".").casefold() or "pdf",
            source_reference=filename[:500], document_metadata=metadata,
        )
        db.add(document)
        db.flush()
    else:
        document.title = title.strip()
        document.description = description.strip()
        document.source_reference = filename[:500]
        document.document_metadata = {**dict(document.document_metadata or {}), **metadata}

    new_chunks: list[TextChunk] = []
    new_rows: list[ContentChunk] = []
    accepted = 0
    for item in chunks:
        index = int(item["chunk_index"])
        content = str(item["content"]).strip()
        if not content:
            raise DocumentProcessingError("Chunks must contain non-empty text")
        vector = _validate_vector(item["embedding"], settings.embedding_dimensions)
        chunk_metadata = dict(item.get("metadata") or {})
        page_number = item.get("page_number")
        existing = db.scalar(
            select(ContentChunk)
            .where(ContentChunk.document_id == document.id, ContentChunk.chunk_index == index)
            .with_for_update()
        )
        if existing and existing.content == content and existing.embedding_model == embedding_model:
            continue
        if existing:
            db.execute(delete(ExtractedTriple).where(ExtractedTriple.source_chunk_id == existing.id))
            db.execute(delete(KnowledgeGraphRelationship).where(KnowledgeGraphRelationship.source_chunk_id == existing.id))
            existing.page_number = page_number
            existing.content = content
            existing.embedding = vector
            existing.embedding_model = embedding_model
            existing.chunk_metadata = chunk_metadata
            row = existing
        else:
            row = ContentChunk(
                document_id=document.id, chunk_index=index, page_number=page_number,
                content=content, embedding=vector, embedding_model=embedding_model,
                chunk_metadata=chunk_metadata,
            )
            db.add(row)
        db.flush()
        accepted += 1
        new_chunks.append(TextChunk(content=content, chunk_index=index, page_number=page_number, metadata=chunk_metadata))
        new_rows.append(row)

    triple_count = _extract_triples_for_chunks(db, new_chunks, new_rows, llm) if new_chunks else 0
    complete = False
    if final_batch:
        if total_chunks is None:
            raise DocumentProcessingError("The final batch must include totalChunks")
        indices = set(db.scalars(select(ContentChunk.chunk_index).where(ContentChunk.document_id == document.id)).all())
        if indices != set(range(total_chunks)):
            raise DocumentProcessingError("The final batch arrived before all chunk indices were stored")
        document.document_metadata = {
            **dict(document.document_metadata or {}),
            "ingestion_status": "complete",
            "ingestion_complete": True,
            "expected_chunk_count": total_chunks,
        }
        complete = True
    db.commit()
    db.refresh(document)
    return document, accepted, triple_count, complete


def approve_triple(
    db: Session,
    triple: ExtractedTriple,
    *,
    reviewer_id: UUID,
    status: str,
    notes: str = "",
    review_scores: dict | None = None,
    embeddings: EmbeddingProvider | None = None,
) -> ExtractedTriple:
    if status not in {"approved", "rejected"}:
        raise ValueError("Review status must be approved or rejected")
    if triple.status != "pending":
        raise ValueError("Only pending triples can be reviewed")
    triple.status = status
    triple.reviewed_by = reviewer_id
    triple.reviewed_at = datetime.now(timezone.utc)
    triple.reviewer_notes = notes[:4000]
    triple.review_scores = review_scores or {}
    if status == "rejected":
        db.commit()
        db.refresh(triple)
        return triple

    chunk = db.get(ContentChunk, triple.source_chunk_id)
    if not chunk:
        raise ValueError("The source chunk for this triple no longer exists")
    document = db.get(ContentDocument, chunk.document_id)
    if not document:
        raise ValueError("The source document for this triple no longer exists")
    embeddings = embeddings or get_embedding_provider()

    def get_or_create_node(name: str, entity_type: str) -> KnowledgeGraphNode:
        normalized = normalize_entity(name)
        node = db.scalar(select(KnowledgeGraphNode).where(KnowledgeGraphNode.normalized_name == normalized))
        context = triple.context.strip()
        if node:
            if context and context not in node.context:
                node.context = (node.context + "\n" + context).strip()[:12000]
            return node
        vector = embeddings.embed([f"{name}. {context}"])[0]
        node = KnowledgeGraphNode(
            name=name.strip(), normalized_name=normalized, entity_type=entity_type.strip() or "mathematical_concept",
            context=context, source_document_id=document.id, source_chunk_id=chunk.id,
            embedding=_validate_vector(vector, settings.embedding_dimensions), embedding_model=embeddings.model_name,
        )
        db.add(node)
        db.flush()
        return node

    source_node = get_or_create_node(triple.entity1, triple.entity1_type)
    target_node = get_or_create_node(triple.entity2, triple.entity2_type)
    relation_exists = db.scalar(select(KnowledgeGraphRelationship.id).where(
        KnowledgeGraphRelationship.source_node_id == source_node.id,
        KnowledgeGraphRelationship.target_node_id == target_node.id,
        KnowledgeGraphRelationship.relationship_type == triple.relationship,
        KnowledgeGraphRelationship.source_chunk_id == chunk.id,
    ))
    if not relation_exists:
        db.add(KnowledgeGraphRelationship(
            source_node_id=source_node.id, target_node_id=target_node.id,
            relationship_type=triple.relationship.strip(), source_document_id=document.id,
            source_chunk_id=chunk.id, validation_status="approved",
        ))
    db.commit()
    db.refresh(triple)
    return triple
