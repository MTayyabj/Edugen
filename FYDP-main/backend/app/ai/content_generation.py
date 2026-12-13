"""KG-RAG synthesis, output validation, lesson persistence, and job processing."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import update
from sqlalchemy.orm import Session

from app.ai.content_schemas import GeneratedLesson
from app.ai.kg_retrieval import KnowledgeBaseEmptyError, retrieve_kg_context
from app.ai.prompts import PROMPT_VERSION, build_lesson_prompt
from app.ai.providers import ProviderError, get_embedding_provider, get_llm_provider
from app.core.config import settings
from app.db.session import SessionLocal
from app.models import GeneratedLesson as GeneratedLessonRecord, GenerationJob

logger = logging.getLogger(__name__)

APPLICATION_LABELS = {
    "computer-science": "Computer Science",
    "civil-engineering": "Civil Engineering",
    "electrical-engineering": "Electrical Engineering",
}


def _mock_lesson(preferences: dict) -> dict:
    topic = preferences["topic"]
    field = APPLICATION_LABELS[preferences["application_field"]]
    return {
        "topic": topic,
        "difficulty": preferences["difficulty"],
        "learningObjectives": [f"Explain the main idea of {topic}.", f"Apply {topic} in a worked problem."],
        "prerequisites": [],
        "introduction": f"This development lesson is an explicit mock response for {topic}; configure a local inference server for real generation.",
        "sections": [{
            "heading": f"Understanding {topic}",
            "explanation": f"Use the approved course context to study {topic}. This mock text verifies the content shape and is not a model-generated lesson.",
            "mathematicalNotation": [],
        }],
        "workedExamples": [
            {"title": "Example 1", "problem": "Solve x + 3 = 7.", "applicationField": field, "steps": [
                {"stepNumber": 1, "explanation": "Subtract 3 from both sides.", "equation": "x + 3 - 3 = 7 - 3", "result": "x = 4"},
            ], "finalAnswer": "x = 4"},
            {"title": "Example 2", "problem": "Solve 2y = 10.", "applicationField": field, "steps": [
                {"stepNumber": 1, "explanation": "Divide both sides by 2.", "equation": "2y / 2 = 10 / 2", "result": "y = 5"},
            ], "finalAnswer": "y = 5"},
        ],
        "applications": [f"A genuine model can connect {topic} to relevant {field} problems when the mathematics supports it."],
        "relatedConcepts": [],
        "keyTakeaways": [f"{topic} should be explained with correct definitions and steps."],
    }


def generate_and_persist_lesson(db: Session, job: GenerationJob) -> GeneratedLessonRecord:
    preferences = dict(job.request_preferences)
    embeddings = get_embedding_provider()
    retrieval = retrieve_kg_context(db, preferences, embeddings)
    prompt = build_lesson_prompt(preferences, retrieval["context"], example_count=settings.generation_examples)
    provider = get_llm_provider()
    content = provider.generate_structured(
        prompt, GeneratedLesson, mock_value=_mock_lesson(preferences),
        max_tokens=settings.llm_max_tokens, temperature=settings.llm_temperature,
    )
    if content.topic.casefold() != preferences["topic"].casefold() or content.difficulty != preferences["difficulty"]:
        raise ProviderError("Generated content did not preserve the validated topic and difficulty", "invalid_model_response")
    if len(content.worked_examples) != settings.generation_examples:
        raise ProviderError("Generated content did not include the configured number of worked examples", "invalid_model_response")
    serialized = content.model_dump(mode="json", by_alias=True)
    trace = retrieval["trace"]
    record = GeneratedLessonRecord(
        user_id=job.user_id,
        topic_id=UUID(preferences["topic_id"]) if preferences.get("topic_id") else None,
        unit_id=UUID(preferences["unit_id"]) if preferences.get("unit_id") else None,
        topic=preferences["topic"], difficulty=preferences["difficulty"],
        preference_snapshot=preferences, generated_content=serialized, retrieval_trace=trace,
        retrieved_node_ids=[item["nodeId"] for item in trace["expandedNodes"]],
        retrieved_chunk_ids=[item["chunkId"] for item in trace["contextSourceChunks"]],
        model_name="mock" if settings.llm_provider == "mock" else settings.llm_model_name,
        embedding_model=embeddings.model_name, prompt_version=PROMPT_VERSION,
        generation_strategy="kg-rag",
    )
    db.add(record)
    db.flush()
    return record


def process_generation_job(job_id: str) -> None:
    """Atomically claim a queued job, run it once, and persist a safe terminal state."""
    db: Session = SessionLocal()
    try:
        now = datetime.now(timezone.utc)
        claimed = db.execute(update(GenerationJob).where(
            GenerationJob.id == UUID(job_id), GenerationJob.status == "queued",
        ).values(status="processing", started_at=now)).rowcount
        db.commit()
        if not claimed:
            return
        job = db.get(GenerationJob, UUID(job_id))
        if not job:
            return
        try:
            lesson = generate_and_persist_lesson(db, job)
            job.lesson_id = lesson.id
            job.status = "completed"
            job.error_code = None
            job.error_detail = None
            job.completed_at = datetime.now(timezone.utc)
            db.commit()
        except KnowledgeBaseEmptyError:
            db.rollback()
            _mark_failed(db, UUID(job_id), "knowledge_base_empty", "No expert-approved mathematics material is available for this topic yet.")
        except ProviderError as exc:
            db.rollback()
            _mark_failed(db, UUID(job_id), exc.code, str(exc))
        except Exception:
            db.rollback()
            logger.exception("Content generation failed for job %s", job_id)
            _mark_failed(db, UUID(job_id), "generation_failed", "The lesson could not be generated. Please try again later.")
    finally:
        db.close()


def _mark_failed(db: Session, job_id: UUID, code: str, detail: str) -> None:
    job = db.get(GenerationJob, job_id)
    if job:
        job.status = "failed"
        job.error_code = code
        job.error_detail = detail[:1000]
        job.completed_at = datetime.now(timezone.utc)
        db.commit()
