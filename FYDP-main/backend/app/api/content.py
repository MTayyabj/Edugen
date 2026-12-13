"""Authenticated generation endpoints and minimal expert review workflow."""

from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ai.content_generation import process_generation_job
from app.ai.document_ingestion import DocumentProcessingError, approve_triple, ingest_document, ingest_precomputed_chunk_batch
from app.ai.kg_retrieval import retrieve_standard_context
from app.ai.providers import ProviderError, get_embedding_provider, get_llm_provider
from app.api.dependencies import get_current_user
from app.core.config import settings
from app.db.session import get_db
from app.models import ContentChunk, ContentDocument, GeneratedLesson, GenerationJob, ExtractedTriple, Topic, Unit, User
from app.schemas import ColabKnowledgeBatch, ContentGenerationRequest, TripleReviewRequest

content_api = APIRouter()


def get_current_admin(user: User = Depends(get_current_user)) -> User:
    if str(user.id) not in settings.configured_kg_admin_user_ids:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Knowledge-base reviewer access is not configured for this account")
    return user


def _job_payload(job: GenerationJob, db: Session) -> dict:
    result = {
        "jobId": str(job.id), "status": job.status,
        "lessonId": str(job.lesson_id) if job.lesson_id else None,
        "createdAt": job.created_at,
    }
    if job.status == "completed" and job.lesson_id:
        lesson = db.get(GeneratedLesson, job.lesson_id)
        if lesson:
            result.update({
                "content": lesson.generated_content,
                "sources": lesson.retrieval_trace.get("contextSourceChunks", []),
                "retrievalTrace": lesson.retrieval_trace,
                "modelName": lesson.model_name,
            })
    if job.status == "failed":
        result["error"] = {"code": job.error_code, "message": job.error_detail}
    return result


@content_api.get("/learning-content/health")
def inference_health(_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    from app.models import BooksEmbeddingChunk, KnowledgeGraphNode

    return {
        "llm": get_llm_provider().health_check(),
        "embeddings": get_embedding_provider().health_check(),
        "knowledgeBase": {
            "embeddedBookChunks": db.scalar(select(func.count(BooksEmbeddingChunk.id)).where(
                BooksEmbeddingChunk.embedding.is_not(None),
            )) or 0,
            "embeddedGraphNodes": db.scalar(select(func.count(KnowledgeGraphNode.id)).where(
                KnowledgeGraphNode.embedding.is_not(None),
                KnowledgeGraphNode.embedding_model == settings.embedding_model_name,
            )) or 0,
        },
    }


@content_api.get("/learning-content/search")
def search_knowledge_base(
    query: str = Query(min_length=3, max_length=2000),
    top_k: int = Query(default=5, ge=1, le=20),
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not query.strip():
        raise HTTPException(status_code=422, detail="A non-empty search query is required")
    try:
        return {"query": query, "results": retrieve_standard_context(db, query.strip(), get_embedding_provider(), top_k=top_k)}
    except ProviderError as exc:
        raise HTTPException(status_code=503, detail={"code": exc.code, "message": str(exc)}) from exc


@content_api.post("/learning-content/generations", status_code=status.HTTP_202_ACCEPTED)
def create_generation(
    payload: ContentGenerationRequest,
    background_tasks: BackgroundTasks,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if settings.llm_provider == "disabled":
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"code": "llm_provider_unconfigured", "message": "Configure an OpenAI-compatible text-generation provider before requesting generated lessons."},
        )
    if settings.llm_provider == "openai_compatible" and not settings.llm_model_name.strip():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"code": "llm_model_unconfigured", "message": "Set LLM_MODEL_NAME to the hosted provider's model before requesting generated lessons."},
        )
    preferences = payload.model_dump(exclude={"topic_id", "unit_id"})
    if payload.unit_id and not payload.topic_id:
        raise HTTPException(status_code=422, detail="A topic is required when a unit is selected")
    if payload.topic_id:
        topic = db.get(Topic, payload.topic_id)
        if not topic:
            raise HTTPException(status_code=404, detail="Mathematics topic not found")
        unit = None
        if payload.unit_id:
            unit = db.get(Unit, payload.unit_id)
            if not unit or unit.topic_id != topic.id:
                raise HTTPException(status_code=422, detail="The selected unit does not belong to this Mathematics topic")
        preferences["topic"] = topic.title
        preferences["topic_id"] = str(topic.id)
        preferences["unit_id"] = str(unit.id) if unit else None
    job = GenerationJob(user_id=user.id, request_preferences=preferences, status="queued")
    db.add(job)
    db.commit()
    db.refresh(job)
    background_tasks.add_task(process_generation_job, str(job.id))
    return {"jobId": str(job.id), "status": job.status, "createdAt": job.created_at}


@content_api.get("/learning-content/generations/{job_id}")
def get_generation(job_id: UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    job = db.scalar(select(GenerationJob).where(GenerationJob.id == job_id, GenerationJob.user_id == user.id))
    if not job:
        raise HTTPException(status_code=404, detail="Generation job not found")
    return _job_payload(job, db)


@content_api.get("/learning-content/lessons/{lesson_id}")
def get_generated_lesson(lesson_id: UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    lesson = db.scalar(select(GeneratedLesson).where(GeneratedLesson.id == lesson_id, GeneratedLesson.user_id == user.id))
    if not lesson:
        raise HTTPException(status_code=404, detail="Generated lesson not found")
    return {
        "lessonId": str(lesson.id), "topic": lesson.topic, "difficulty": lesson.difficulty,
        "content": lesson.generated_content, "sources": lesson.retrieval_trace.get("contextSourceChunks", []),
        "retrievalTrace": lesson.retrieval_trace, "createdAt": lesson.created_at,
    }


@content_api.get("/learning-content/lessons")
def list_generated_lessons(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    lessons = db.scalars(select(GeneratedLesson).where(GeneratedLesson.user_id == user.id).order_by(GeneratedLesson.created_at.desc()).limit(50)).all()
    return [{"lessonId": str(item.id), "topic": item.topic, "difficulty": item.difficulty, "createdAt": item.created_at} for item in lessons]


@content_api.get("/learning-content/topics/{topic_id}/lessons")
def list_topic_generated_lessons(topic_id: UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not db.get(Topic, topic_id):
        raise HTTPException(status_code=404, detail="Mathematics topic not found")
    lessons = db.scalars(
        select(GeneratedLesson)
        .where(GeneratedLesson.user_id == user.id, GeneratedLesson.topic_id == topic_id)
        .order_by(GeneratedLesson.created_at.desc())
        .limit(50)
    ).all()
    result = []
    for item in lessons:
        unit = db.get(Unit, item.unit_id) if item.unit_id else None
        result.append({
            "lessonId": str(item.id),
            "topicId": str(item.topic_id),
            "unitId": str(item.unit_id) if item.unit_id else None,
            "unitTitle": unit.title if unit else None,
            "topic": item.topic,
            "difficulty": item.difficulty,
            "content": item.generated_content,
            "sources": item.retrieval_trace.get("contextSourceChunks", []),
            "createdAt": item.created_at,
        })
    return result


@content_api.post("/admin/knowledge-base/documents", status_code=status.HTTP_201_CREATED)
async def add_knowledge_document(
    request: Request,
    _admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    try:
        form = await request.form()
        uploaded = form.get("file")
        title = str(form.get("title") or "").strip()
        description = str(form.get("description") or "").strip()
        if uploaded is None or not hasattr(uploaded, "read") or not getattr(uploaded, "filename", None):
            raise HTTPException(status_code=422, detail="A document file is required")
        if not title:
            raise HTTPException(status_code=422, detail="A document title is required")
        data = await uploaded.read()
        if len(data) > 20 * 1024 * 1024:
            raise HTTPException(status_code=413, detail="Document files may be up to 20 MB")
        document, chunk_count, triple_count = ingest_document(
            db, title=title, description=description, filename=uploaded.filename, data=data,
        )
        return {"documentId": str(document.id), "title": document.title, "chunksCreated": chunk_count, "pendingTriples": triple_count}
    except DocumentProcessingError as exc:
        db.rollback()
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except ProviderError as exc:
        db.rollback()
        raise HTTPException(status_code=503, detail={"code": exc.code, "message": str(exc)}) from exc
    except Exception:
        db.rollback()
        raise


@content_api.get("/admin/knowledge-base/colab/config")
def colab_import_config(_admin: User = Depends(get_current_admin)):
    embeddings = get_embedding_provider()
    return {
        "embeddingProvider": settings.embedding_provider,
        "embeddingModel": embeddings.model_name,
        "embeddingDimensions": settings.embedding_dimensions,
        "maxBatchChunks": 16,
        "maxChunkCharacters": 20000,
    }


@content_api.post("/admin/knowledge-base/colab/batches", status_code=status.HTTP_200_OK)
def import_colab_batch(
    payload: ColabKnowledgeBatch,
    _admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    try:
        document, accepted, triples, complete = ingest_precomputed_chunk_batch(
            db,
            document_key=payload.document_key,
            title=payload.title,
            description=payload.description,
            filename=payload.filename,
            document_metadata=payload.document_metadata,
            embedding_model=payload.embedding_model,
            chunks=[item.model_dump() for item in payload.chunks],
            final_batch=payload.final_batch,
            total_chunks=payload.total_chunks,
        )
        return {
            "documentId": str(document.id),
            "chunksAccepted": len(payload.chunks),
            "chunksCreatedOrUpdated": accepted,
            "pendingTriplesCreated": triples,
            "complete": complete,
        }
    except DocumentProcessingError as exc:
        db.rollback()
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except ProviderError as exc:
        db.rollback()
        raise HTTPException(status_code=503, detail={"code": exc.code, "message": str(exc)}) from exc
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception:
        db.rollback()
        raise


@content_api.get("/admin/knowledge-base/colab/documents/{document_id}")
def verify_colab_document(
    document_id: UUID,
    _admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    document = db.get(ContentDocument, document_id)
    if not document:
        raise HTTPException(status_code=404, detail="Knowledge-base document not found")
    chunks = db.scalar(select(func.count(ContentChunk.id)).where(ContentChunk.document_id == document.id)) or 0
    pending = db.scalar(
        select(func.count(ExtractedTriple.id))
        .join(ContentChunk, ExtractedTriple.source_chunk_id == ContentChunk.id)
        .where(ContentChunk.document_id == document.id, ExtractedTriple.status == "pending")
    ) or 0
    metadata = dict(document.document_metadata or {})
    return {
        "documentId": str(document.id),
        "title": document.title,
        "sourceReference": document.source_reference,
        "storedChunkCount": chunks,
        "pendingTripleCount": pending,
        "expectedChunkCount": metadata.get("expected_chunk_count"),
        "ingestionStatus": metadata.get("ingestion_status", "complete"),
        "ingestionComplete": bool(metadata.get("ingestion_complete", False)),
        "embeddingModel": metadata.get("embedding_model"),
        "documentMetadata": metadata,
    }


@content_api.get("/admin/knowledge-base/triples")
def list_extracted_triples(
    status_filter: str = "pending",
    _admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    if status_filter not in {"pending", "approved", "rejected", "all"}:
        raise HTTPException(status_code=422, detail="status must be pending, approved, rejected, or all")
    query = select(ExtractedTriple).order_by(ExtractedTriple.created_at)
    if status_filter != "all":
        query = query.where(ExtractedTriple.status == status_filter)
    triples = db.scalars(query.limit(200)).all()
    result = []
    for triple in triples:
        chunk = db.get(ContentChunk, triple.source_chunk_id)
        document = db.get(ContentDocument, chunk.document_id) if chunk else None
        result.append({
            "id": str(triple.id), "entity1": triple.entity1, "entity1Type": triple.entity1_type,
            "relationship": triple.relationship, "entity2": triple.entity2, "entity2Type": triple.entity2_type,
            "context": triple.context, "status": triple.status, "reviewerNotes": triple.reviewer_notes,
            "reviewScores": triple.review_scores,
            "source": {
                "documentId": str(document.id) if document else None,
                "title": document.title if document else None,
                "sourceReference": document.source_reference if document else None,
                "chunkId": str(chunk.id) if chunk else None,
                "pageNumber": chunk.page_number if chunk else None,
                "excerpt": chunk.content[:2000] if chunk else None,
            },
        })
    return result


@content_api.post("/admin/knowledge-base/triples/{triple_id}/review")
def review_extracted_triple(
    triple_id: UUID,
    payload: TripleReviewRequest,
    admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    triple = db.get(ExtractedTriple, triple_id)
    if not triple:
        raise HTTPException(status_code=404, detail="Extracted triple not found")
    try:
        reviewed = approve_triple(
            db, triple, reviewer_id=admin.id, status=payload.status, notes=payload.notes,
            review_scores={
                "precision": payload.precision,
                "completeness": payload.completeness,
                "pedagogicalRelevance": payload.pedagogical_relevance,
            },
        )
        return {"id": str(reviewed.id), "status": reviewed.status, "reviewedBy": str(reviewed.reviewed_by), "reviewedAt": reviewed.reviewed_at}
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ProviderError as exc:
        db.rollback()
        raise HTTPException(status_code=503, detail={"code": exc.code, "message": str(exc)}) from exc
