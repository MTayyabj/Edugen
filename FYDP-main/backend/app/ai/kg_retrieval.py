"""Semantic retrieval, bounded graph traversal, ranking, and source-grounded context."""

from __future__ import annotations

import json
import math
from typing import Any
from uuid import UUID

from sqlalchemy import bindparam, or_, select, text
from sqlalchemy.orm import Session

from app.ai.providers import EmbeddingProvider
from app.core.config import settings
from app.db.vector import serialize_vector
from app.models import BooksEmbeddingChunk, ContentChunk, ContentDocument, KnowledgeGraphNode, KnowledgeGraphRelationship


class KnowledgeBaseEmptyError(RuntimeError):
    pass


def _embed_query(embeddings: EmbeddingProvider, query: str) -> list[float]:
    if embeddings.model_name.casefold() == "baai/bge-base-en-v1.5":
        query = f"Represent this sentence for searching relevant passages: {query}"
    return embeddings.embed([query])[0]


def build_retrieval_query(preferences: dict[str, Any]) -> str:
    return (
        f"Topic: {preferences['topic']}\n"
        f"Difficulty: {preferences['difficulty']}\n"
        f"English proficiency: {preferences['english_proficiency']}\n"
        f"Application field: {preferences['application_field']}\n\n"
        "Retrieve relevant mathematics concepts, their prerequisites, connected concepts, definitions, "
        "and explanations that can ground a structured learning lesson."
    )


def cosine_similarity(first: list[float] | None, second: list[float]) -> float:
    if not first or len(first) != len(second):
        return 0.0
    norm_first = math.sqrt(sum(value * value for value in first))
    norm_second = math.sqrt(sum(value * value for value in second))
    if not norm_first or not norm_second:
        return 0.0
    return sum(a * b for a, b in zip(first, second)) / (norm_first * norm_second)


def _initial_nodes(db: Session, vector: list[float], model_name: str, k: int) -> list[tuple[KnowledgeGraphNode, float]]:
    if db.bind and db.bind.dialect.name == "postgresql":
        rows = db.execute(text("""
            SELECT id, 1 - (embedding <=> CAST(:embedding AS vector)) AS similarity
            FROM knowledge_graph_nodes
            WHERE embedding IS NOT NULL AND embedding_model = :model_name
            ORDER BY embedding <=> CAST(:embedding AS vector)
            LIMIT :limit
        """), {"embedding": serialize_vector(vector), "model_name": model_name, "limit": k}).all()
        return [(db.get(KnowledgeGraphNode, node_id), float(score)) for node_id, score in rows if db.get(KnowledgeGraphNode, node_id)]
    nodes = db.scalars(select(KnowledgeGraphNode).where(
        KnowledgeGraphNode.embedding.is_not(None), KnowledgeGraphNode.embedding_model == model_name,
    )).all()
    return sorted(((node, cosine_similarity(node.embedding, vector)) for node in nodes), key=lambda item: (-item[1], str(item[0].id)))[:k]


def _initial_chunks(db: Session, vector: list[float], model_name: str, k: int) -> list[tuple[ContentChunk, float]]:
    approved_ids = db.scalars(select(KnowledgeGraphRelationship.source_chunk_id).where(
        KnowledgeGraphRelationship.validation_status == "approved",
    ).distinct()).all()
    if not approved_ids:
        return []
    if db.bind and db.bind.dialect.name == "postgresql":
        statement = text("""
            SELECT id, 1 - (embedding <=> CAST(:embedding AS vector)) AS similarity
            FROM content_chunks
            WHERE id IN :chunk_ids AND embedding IS NOT NULL AND embedding_model = :model_name
            ORDER BY embedding <=> CAST(:embedding AS vector)
            LIMIT :limit
        """).bindparams(bindparam("chunk_ids", expanding=True))
        rows = db.execute(statement, {
            "embedding": serialize_vector(vector), "chunk_ids": list(approved_ids), "model_name": model_name, "limit": k,
        }).all()
        return [(db.get(ContentChunk, chunk_id), float(score)) for chunk_id, score in rows if db.get(ContentChunk, chunk_id)]
    chunks = db.scalars(select(ContentChunk).where(
        ContentChunk.id.in_(approved_ids), ContentChunk.embedding.is_not(None), ContentChunk.embedding_model == model_name,
    )).all()
    return sorted(((chunk, cosine_similarity(chunk.embedding, vector)) for chunk in chunks), key=lambda item: (-item[1], str(item[0].id)))[:k]


def _initial_books(db: Session, vector: list[float], k: int) -> list[tuple[BooksEmbeddingChunk, float]]:
    """Search the existing imported book corpus, which has no model-name column."""
    if db.bind and db.bind.dialect.name == "postgresql":
        rows = db.execute(text("""
            SELECT id, 1 - (embedding <=> CAST(:embedding AS vector)) AS similarity
            FROM books_embeddings
            WHERE embedding IS NOT NULL
            ORDER BY embedding <=> CAST(:embedding AS vector)
            LIMIT :limit
        """), {"embedding": serialize_vector(vector), "limit": k}).all()
        return [
            (chunk, float(score))
            for chunk_id, score in rows
            if (chunk := db.get(BooksEmbeddingChunk, chunk_id)) is not None
        ]
    chunks = db.scalars(select(BooksEmbeddingChunk).where(BooksEmbeddingChunk.embedding.is_not(None))).all()
    return sorted(
        ((chunk, cosine_similarity(chunk.embedding, vector)) for chunk in chunks),
        key=lambda item: (-item[1], item[0].id),
    )[:k]


def _book_chunk_context(chunk: BooksEmbeddingChunk, score: float) -> dict[str, Any]:
    metadata = chunk.chunk_metadata or {}
    page = metadata.get("start_page") or metadata.get("end_page")
    section = metadata.get("section") or ""
    chapter = metadata.get("chapter") or ""
    subsection = metadata.get("subsection") or ""
    title = section or subsection or chapter or "Imported book corpus"
    return {
        "chunkId": f"books_embeddings:{chunk.id}",
        "documentId": None,
        "sourceReference": "books_embeddings",
        "title": title,
        "pageNumber": page,
        "chapter": chapter,
        "section": section,
        "subsection": subsection,
        "similarity": round(score, 6),
        "content": chunk.chunk_text,
    }


def _retrieve_books_only(
    db: Session,
    query: str,
    vector: list[float],
    *,
    top_k: int,
    max_context_characters: int,
) -> dict[str, Any]:
    rows = _initial_books(db, vector, max(top_k * 2, 10))
    if not rows:
        raise KnowledgeBaseEmptyError("No embedded textbook chunks are available for retrieval")
    ranked_chunks = [_book_chunk_context(chunk, score) for chunk, score in rows]
    context, references = construct_context(db, [], [], ranked_chunks, max_characters=max_context_characters)
    selected_ids = set(references["chunk_ids"])
    trace = {
        "query": query,
        "initialNodes": [],
        "expandedNodes": [],
        "traversedRelationships": [],
        "maximumTraversalDepth": 0,
        "observedTraversalDepth": 0,
        "retrievedSourceChunks": [{
            "chunkId": item["chunkId"], "similarity": item["similarity"],
            "source": {
                "documentId": None, "title": item["title"], "sourceReference": item["sourceReference"],
                "pageNumber": item["pageNumber"], "chapter": item["chapter"],
                "section": item["section"], "subsection": item["subsection"],
            },
        } for item in ranked_chunks],
        "contextSourceChunks": [{
            "chunkId": item["chunkId"], "documentId": None, "title": item["title"],
            "sourceReference": item["sourceReference"], "pageNumber": item["pageNumber"],
            "chapter": item["chapter"], "section": item["section"],
            "subsection": item["subsection"], "similarity": item["similarity"],
        } for item in ranked_chunks if item["chunkId"] in selected_ids],
        "finalContextReferences": references,
        "contextCharacters": sum(len(json.dumps(value, ensure_ascii=False)) for values in context.values() for value in values),
        "retrievalStrategy": "book-vector-rag",
    }
    return {"query": query, "context": context, "trace": trace}


def _traverse(
    db: Session,
    initial: list[tuple[KnowledgeGraphNode, float]],
    *,
    maximum_depth: int,
    maximum_nodes: int,
) -> tuple[dict[UUID, int], list[tuple[KnowledgeGraphRelationship, UUID, str]]]:
    depths = {node.id: 0 for node, _ in initial[:maximum_nodes]}
    frontier = set(depths)
    traversed: dict[UUID, tuple[KnowledgeGraphRelationship, UUID, str]] = {}
    for depth in range(1, maximum_depth + 1):
        if not frontier or len(depths) >= maximum_nodes:
            break
        relations = db.scalars(select(KnowledgeGraphRelationship).where(
            KnowledgeGraphRelationship.validation_status == "approved",
            or_(KnowledgeGraphRelationship.source_node_id.in_(frontier), KnowledgeGraphRelationship.target_node_id.in_(frontier)),
        )).all()
        next_frontier: set[UUID] = set()
        for relation in relations:
            if relation.source_node_id in frontier:
                reached = relation.target_node_id
                direction = "forward"
                from_id = relation.source_node_id
            else:
                reached = relation.source_node_id
                direction = "reverse"
                from_id = relation.target_node_id
            traversed[relation.id] = (relation, from_id, direction)
            if reached not in depths and len(depths) < maximum_nodes:
                depths[reached] = depth
                next_frontier.add(reached)
        frontier = next_frontier
    return depths, list(traversed.values())


def _source_reference(db: Session, document_id: UUID | None, page_number: int | None = None) -> dict[str, Any]:
    document = db.get(ContentDocument, document_id) if document_id else None
    return {
        "documentId": str(document.id) if document else None,
        "title": document.title if document else "Unknown source",
        "sourceReference": document.source_reference if document else None,
        "pageNumber": page_number,
    }


def construct_context(
    db: Session,
    ranked_nodes: list[dict[str, Any]],
    relations: list[dict[str, Any]],
    ranked_chunks: list[dict[str, Any]],
    *,
    max_characters: int,
) -> tuple[dict[str, list[dict[str, Any]]], dict[str, list[str]]]:
    """Build a size-limited context while preserving traceable source references."""
    context: dict[str, list[dict[str, Any]]] = {"nodes": [], "relationships": [], "chunks": []}
    references: dict[str, list[str]] = {"node_ids": [], "relationship_ids": [], "chunk_ids": []}
    used = 0

    def add(category: str, item: dict[str, Any], reference_key: str, reference_id: str) -> None:
        nonlocal used
        encoded = json.dumps(item, ensure_ascii=False)
        if used + len(encoded) > max_characters:
            return
        context[category].append(item)
        references[reference_key].append(reference_id)
        used += len(encoded)

    # Concepts and their connecting edges establish the graph structure first.
    for item in ranked_nodes:
        add("nodes", item, "node_ids", item["id"])
    visible_nodes = {item["id"] for item in context["nodes"]}
    for item in relations:
        if item["sourceNodeId"] in visible_nodes and item["targetNodeId"] in visible_nodes:
            add("relationships", item, "relationship_ids", item["id"])
    for item in ranked_chunks:
        add("chunks", item, "chunk_ids", item["chunkId"])
    return context, references


def retrieve_kg_context(
    db: Session,
    preferences: dict[str, Any],
    embeddings: EmbeddingProvider,
    *,
    initial_top_k: int | None = None,
    maximum_depth: int | None = None,
    maximum_nodes: int | None = None,
    max_context_characters: int | None = None,
) -> dict[str, Any]:
    query = build_retrieval_query(preferences)
    query_vector = _embed_query(embeddings, query)
    if len(query_vector) != settings.embedding_dimensions:
        raise ValueError("Query embedding dimensions do not match the indexed knowledge base")
    k = initial_top_k or settings.initial_top_k
    depth_limit = settings.max_traversal_depth if maximum_depth is None else maximum_depth
    node_limit = settings.max_expanded_nodes if maximum_nodes is None else maximum_nodes
    context_limit = settings.max_context_characters if max_context_characters is None else max_context_characters

    initial = _initial_nodes(db, query_vector, embeddings.model_name, min(k, node_limit))
    if not initial:
        return _retrieve_books_only(
            db, query, query_vector, top_k=k, max_context_characters=context_limit,
        )
    depths, traversed_rows = _traverse(db, initial, maximum_depth=depth_limit, maximum_nodes=node_limit)
    nodes = db.scalars(select(KnowledgeGraphNode).where(KnowledgeGraphNode.id.in_(depths))).all()
    scores = {node.id: cosine_similarity(node.embedding, query_vector) for node in nodes}
    initial_scores = {node.id: score for node, score in initial}
    for node_id, score in initial_scores.items():
        scores[node_id] = score
    ranked_nodes = sorted(nodes, key=lambda node: (-scores.get(node.id, 0.0), str(node.id)))

    node_context: list[dict[str, Any]] = []
    for node in ranked_nodes:
        node_source_chunk = db.get(ContentChunk, node.source_chunk_id) if node.source_chunk_id else None
        node_context.append({
            "id": str(node.id), "name": node.name, "entityType": node.entity_type, "context": node.context,
            "similarity": round(scores.get(node.id, 0.0), 6), "traversalDepth": depths[node.id],
            "source": _source_reference(db, node.source_document_id, node_source_chunk.page_number if node_source_chunk else None),
        })

    relation_context: list[dict[str, Any]] = []
    source_chunk_ids: set[UUID] = set()
    for relation, traversed_from, direction in traversed_rows:
        source_chunk_ids.add(relation.source_chunk_id)
        source_chunk = db.get(ContentChunk, relation.source_chunk_id)
        relation_context.append({
            "id": str(relation.id), "sourceNodeId": str(relation.source_node_id),
            "relationship": relation.relationship_type, "targetNodeId": str(relation.target_node_id),
            "traversedFromNodeId": str(traversed_from), "traversalDirection": direction,
            "source": _source_reference(db, relation.source_document_id, source_chunk.page_number if source_chunk else None),
        })

    semantic_chunks = _initial_chunks(db, query_vector, embeddings.model_name, max(k, 5))
    chunk_scores = {chunk.id: score for chunk, score in semantic_chunks}
    source_chunk_ids.update(chunk.id for chunk, _ in semantic_chunks)
    chunks = db.scalars(select(ContentChunk).where(ContentChunk.id.in_(source_chunk_ids))).all() if source_chunk_ids else []
    ranked_chunk_rows = sorted(chunks, key=lambda chunk: (-chunk_scores.get(chunk.id, cosine_similarity(chunk.embedding, query_vector)), str(chunk.id)))
    chunk_context = []
    for chunk in ranked_chunk_rows[: max(k * 2, 10)]:
        document = db.get(ContentDocument, chunk.document_id)
        chunk_context.append({
            "chunkId": str(chunk.id), "documentId": str(chunk.document_id),
            "sourceReference": document.source_reference if document else None,
            "title": document.title if document else "Unknown source", "pageNumber": chunk.page_number,
            "similarity": round(chunk_scores.get(chunk.id, cosine_similarity(chunk.embedding, query_vector)), 6),
            "content": chunk.content,
        })

    book_chunks = _initial_books(db, query_vector, max(k, 5))
    chunk_context.extend(_book_chunk_context(chunk, score) for chunk, score in book_chunks)

    context, context_references = construct_context(
        db, node_context, relation_context, chunk_context, max_characters=context_limit,
    )
    context_chunk_ids = set(context_references["chunk_ids"])
    trace = {
        "query": query,
        "initialNodes": [{"nodeId": str(node.id), "name": node.name, "similarity": round(score, 6)} for node, score in initial],
        "expandedNodes": [{"nodeId": str(node.id), "name": node.name, "similarity": round(scores.get(node.id, 0.0), 6), "depth": depths[node.id]} for node in ranked_nodes],
        "traversedRelationships": relation_context,
        "maximumTraversalDepth": depth_limit,
        "observedTraversalDepth": max(depths.values(), default=0),
        "retrievedSourceChunks": [
            {"chunkId": str(chunk.id), "similarity": round(chunk_scores.get(chunk.id, cosine_similarity(chunk.embedding, query_vector)), 6), "source": _source_reference(db, chunk.document_id, chunk.page_number)}
            for chunk in ranked_chunk_rows
        ] + [{
            "chunkId": item["chunkId"], "similarity": item["similarity"],
            "source": {
                "documentId": None, "title": item["title"], "sourceReference": item["sourceReference"],
                "pageNumber": item["pageNumber"], "chapter": item["chapter"],
                "section": item["section"], "subsection": item["subsection"],
            },
        } for item in chunk_context if item["sourceReference"] == "books_embeddings"],
        "contextSourceChunks": [{
            "chunkId": item["chunkId"], "documentId": item["documentId"], "title": item["title"],
            "sourceReference": item["sourceReference"], "pageNumber": item["pageNumber"],
            "similarity": item["similarity"],
        } | {key: item[key] for key in ("chapter", "section", "subsection") if key in item}
        for item in chunk_context if item["chunkId"] in context_chunk_ids],
        "finalContextReferences": context_references,
        "contextCharacters": sum(len(json.dumps(value, ensure_ascii=False)) for values in context.values() for value in values),
        "retrievalStrategy": "knowledge-graph-enhanced-rag+book-vectors" if book_chunks else "knowledge-graph-enhanced-rag",
    }
    return {"query": query, "context": context, "trace": trace}


def retrieve_standard_context(db: Session, query: str, embeddings: EmbeddingProvider, *, top_k: int = 5) -> list[dict[str, Any]]:
    """Vector-only baseline used by technical verification; production generation uses KG traversal."""
    query_vector = _embed_query(embeddings, query)
    rows = _initial_chunks(db, query_vector, embeddings.model_name, top_k)
    result = [{
        "chunkId": str(chunk.id), "content": chunk.content,
        "similarity": round(score, 6), "source": _source_reference(db, chunk.document_id, chunk.page_number),
    } for chunk, score in rows]
    for chunk, score in _initial_books(db, query_vector, top_k):
        item = _book_chunk_context(chunk, score)
        result.append({
            "chunkId": item["chunkId"], "content": item["content"], "similarity": item["similarity"],
            "source": {
                "documentId": None, "title": item["title"], "sourceReference": item["sourceReference"],
                "pageNumber": item["pageNumber"], "chapter": item["chapter"],
                "section": item["section"], "subsection": item["subsection"],
            },
        })
    return sorted(result, key=lambda item: (-item["similarity"], item["chunkId"]))[:top_k]
