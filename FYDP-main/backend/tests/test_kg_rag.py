"""Offline KG-RAG pipeline, validation, ownership, and inference error checks."""

from datetime import datetime, timedelta, timezone
from uuid import UUID

import pytest
from sqlalchemy import func, select

from app.ai.content_generation import process_generation_job
from app.ai.content_schemas import GeneratedLesson
from app.ai.document_ingestion import approve_triple, chunk_text, extract_document_pages, ingest_document, normalize_entity
from app.ai.kg_retrieval import retrieve_kg_context, retrieve_standard_context
from app.ai.job_worker import _recover_stale_jobs
from app.ai.prompts import build_lesson_prompt
from app.ai.providers import MockEmbeddingProvider, OpenAICompatibleLLMProvider, ProviderError, ProviderTimeout
from app.core.config import settings
from app.models import (
    ContentChunk, ContentDocument, ExtractedTriple, GeneratedLesson as GeneratedLessonRecord,
    GenerationJob, KnowledgeGraphNode, KnowledgeGraphRelationship, Topic, Unit, User,
)


class FixedTripleProvider:
    def generate_structured(self, prompt, schema, **kwargs):
        assert "[Entity1, Relationship, Entity2]" in prompt
        return schema.model_validate({"triples": [{
            "entity1": "Linear Equations", "relationship": "Requires", "entity2": "Basic Arithmetic",
            "entity1Type": "mathematical_topic", "entity2Type": "prerequisite", "context": "Solving equations uses arithmetic operations.",
        }]})

    def generate(self, prompt, **kwargs):
        return "{}"

    def health_check(self):
        return True


def _add_graph(db, *, chain=True):
    embeddings = MockEmbeddingProvider("mock-hash-v1", settings.embedding_dimensions)
    document = ContentDocument(title="Algebra lecture notes", description="Approved source", source_type="txt", source_reference="algebra-notes.txt", document_metadata={})
    db.add(document)
    db.flush()
    chunk = ContentChunk(document_id=document.id, chunk_index=0, page_number=1, content="Linear equations are solved using inverse arithmetic operations.", embedding=embeddings.embed(["Linear equations are solved using inverse arithmetic operations."])[0], embedding_model=embeddings.model_name, chunk_metadata={})
    db.add(chunk)
    db.flush()
    names = ["Linear Equations", "Basic Arithmetic"] + (["Integers"] if chain else [])
    nodes = []
    for name in names:
        node = KnowledgeGraphNode(
            name=name, normalized_name=normalize_entity(name), entity_type="mathematical_concept",
            context=f"{name} is a mathematics concept.", source_document_id=document.id, source_chunk_id=chunk.id,
            embedding=embeddings.embed([f"{name}. {name} is a mathematics concept."])[0], embedding_model=embeddings.model_name,
        )
        db.add(node)
        nodes.append(node)
    db.flush()
    db.add(KnowledgeGraphRelationship(source_node_id=nodes[0].id, target_node_id=nodes[1].id, relationship_type="requires", source_document_id=document.id, source_chunk_id=chunk.id, validation_status="approved"))
    if chain:
        db.add(KnowledgeGraphRelationship(source_node_id=nodes[1].id, target_node_id=nodes[2].id, relationship_type="uses", source_document_id=document.id, source_chunk_id=chunk.id, validation_status="approved"))
    db.commit()
    return embeddings, document, chunk, nodes


def test_text_extraction_and_approximately_1000_token_chunking():
    pages = extract_document_pages("lesson.txt", "Algebra uses equations.\n".encode("utf-8"))
    assert pages == [("Algebra uses equations.\n", None)]
    chunks = chunk_text("equation " * 2100, max_tokens=1000, overlap=100)
    assert len(chunks) == 3
    assert [chunk.metadata["approximate_token_count"] for chunk in chunks] == [1000, 1000, 300]
    assert chunks[1].content.startswith("equation equation")
    with pytest.raises(ValueError):
        chunk_text("a b", max_tokens=10, overlap=10)


def test_entity_normalization_and_pending_then_approved_triple(test_session_factory):
    db = test_session_factory()
    try:
        user = User(email="reviewer@example.test", username="reviewer", display_name="Reviewer", password_hash=None, preferences={}, character={})
        db.add(user)
        db.commit()
        document, count, pending = ingest_document(
            db, title="Algebra", description="", filename="algebra.txt",
            data=b"Linear equations use arithmetic operations.", llm=FixedTripleProvider(),
            embeddings=MockEmbeddingProvider("mock-hash-v1", settings.embedding_dimensions),
        )
        assert count == 1 and pending == 1
        triple = db.scalar(select(ExtractedTriple).where(ExtractedTriple.status == "pending"))
        assert triple and triple.source_chunk_id
        assert db.scalar(select(func.count(KnowledgeGraphNode.id))) == 0
        approve_triple(db, triple, reviewer_id=user.id, status="approved", embeddings=MockEmbeddingProvider("mock-hash-v1", settings.embedding_dimensions))
        assert db.get(ExtractedTriple, triple.id).status == "approved"
        assert db.scalar(select(func.count(KnowledgeGraphNode.id))) == 2
        assert db.scalar(select(func.count(KnowledgeGraphRelationship.id))) == 1
        assert normalize_entity(" Linear-Equations ") == "linear equations"
    finally:
        db.close()


def test_rejected_triple_never_enters_the_production_graph(test_session_factory):
    db = test_session_factory()
    try:
        user = User(email="reviewreject@example.test", username="rejector", display_name="Reviewer", password_hash=None, preferences={}, character={})
        db.add(user)
        db.flush()
        doc = ContentDocument(title="Notes", description="", source_type="txt", source_reference="notes.txt", document_metadata={})
        db.add(doc)
        db.flush()
        chunk = ContentChunk(document_id=doc.id, chunk_index=0, content="unsupported claim", embedding=None, embedding_model=None, chunk_metadata={})
        db.add(chunk)
        db.flush()
        triple = ExtractedTriple(entity1="A", relationship="implies", entity2="B", context="", source_chunk_id=chunk.id, status="pending")
        db.add(triple)
        db.commit()
        approve_triple(db, triple, reviewer_id=user.id, status="rejected")
        assert db.scalar(select(func.count(KnowledgeGraphNode.id))) == 0
        assert db.scalar(select(func.count(KnowledgeGraphRelationship.id))) == 0
    finally:
        db.close()


def test_semantic_top_k_traversal_depth_ranking_and_standard_rag_comparison(test_session_factory):
    db = test_session_factory()
    try:
        embeddings, _, _, nodes = _add_graph(db, chain=True)
        preferences = {"topic": "Linear Equations", "difficulty": "easy", "english_proficiency": "beginner", "application_field": "computer-science"}
        shallow = retrieve_kg_context(db, preferences, embeddings, initial_top_k=1, maximum_depth=1, maximum_nodes=10)
        assert len(shallow["trace"]["initialNodes"]) == 1
        assert len(shallow["trace"]["expandedNodes"]) == 2
        assert shallow["trace"]["observedTraversalDepth"] == 1
        assert len(shallow["trace"]["traversedRelationships"]) >= 1
        scores = [item["similarity"] for item in shallow["trace"]["expandedNodes"]]
        assert scores == sorted(scores, reverse=True)

        deeper = retrieve_kg_context(db, preferences, embeddings, initial_top_k=1, maximum_depth=2, maximum_nodes=10)
        assert any(item["name"] == "Integers" and item["depth"] == 2 for item in deeper["trace"]["expandedNodes"])
        assert deeper["context"]["relationships"]
        assert deeper["context"]["chunks"]
        standard = retrieve_standard_context(db, deeper["query"], embeddings, top_k=1)
        assert len(standard) == 1
        assert len(deeper["context"]["nodes"]) > len(standard)
        assert all(len(vector) == settings.embedding_dimensions for vector in embeddings.embed(["test"]))
    finally:
        db.close()


def test_context_size_cap_and_prompt_personalization(test_session_factory):
    db = test_session_factory()
    try:
        embeddings, _, _, _ = _add_graph(db)
        preferences = {"topic": "Linear Equations", "difficulty": "hard", "english_proficiency": "advanced", "application_field": "civil-engineering"}
        retrieval = retrieve_kg_context(db, preferences, embeddings, max_context_characters=500)
        context_characters = sum(len(str(item)) for items in retrieval["context"].values() for item in items)
        assert context_characters <= 1000
        prompt = build_lesson_prompt(preferences, retrieval["context"], example_count=2)
        assert "Linear Equations" in prompt
        assert "civil-engineering" in prompt
        assert "advanced" in prompt and "hard" in prompt
        assert "VALIDATED KNOWLEDGE-GRAPH RELATIONSHIPS" in prompt
    finally:
        db.close()


def test_structured_lesson_schema_rejects_incomplete_or_misordered_output():
    valid = {
        "topic": "Linear Equations", "difficulty": "easy", "learningObjectives": ["Solve an equation."],
        "introduction": "An equation states two expressions are equal.",
        "sections": [{"heading": "Balance", "explanation": "Keep both sides equal."}],
        "workedExamples": [{"title": "Example", "problem": "x + 1 = 2", "steps": [
            {"stepNumber": 1, "explanation": "Subtract one.", "equation": "x = 2 - 1", "result": "x = 1"},
        ], "finalAnswer": "x = 1"}],
        "keyTakeaways": ["Use the same operation on both sides."],
    }
    assert GeneratedLesson.model_validate(valid).topic == "Linear Equations"
    with pytest.raises(Exception):
        GeneratedLesson.model_validate({**valid, "sections": []})
    with pytest.raises(Exception):
        GeneratedLesson.model_validate({**valid, "workedExamples": [{**valid["workedExamples"][0], "steps": [{"stepNumber": 2, "explanation": "Skip", "result": "x=1"}]}]})


def test_generation_persistence_jwt_ownership_and_job_status(client, test_session_factory, monkeypatch):
    from app.ai import content_generation

    monkeypatch.setattr(content_generation, "SessionLocal", test_session_factory)
    monkeypatch.setattr(settings, "llm_provider", "mock")
    created_response = client.post("/api/v1/auth/register", json={"fullName": "Math Student", "username": "mathstudent2", "email": "mathstudent2@example.com", "password": "correct horse battery"})
    assert created_response.status_code == 201, created_response.text
    created = created_response.json()
    other_response = client.post("/api/v1/auth/register", json={"fullName": "Other Student", "username": "otherstudent2", "email": "otherstudent2@example.com", "password": "correct horse battery"})
    assert other_response.status_code == 201, other_response.text
    other = other_response.json()
    graph_db = test_session_factory()
    try:
        topic = Topic(slug="linear-equations-topic", title="Linear Equations", description="Equations with variables")
        graph_db.add(topic)
        graph_db.flush()
        unit = Unit(topic_id=topic.id, slug="solving-equations", title="Solving Equations")
        graph_db.add(unit)
        graph_db.commit()
        _add_graph(graph_db)
        topic_id = str(topic.id)
        unit_id = str(unit.id)
    finally:
        graph_db.close()
    headers = {"Authorization": f"Bearer {created['accessToken']}"}
    response = client.post("/api/v1/learning-content/generations", headers=headers, json={
        "topic": "Learner supplied text is ignored", "topicId": topic_id, "unitId": unit_id,
        "englishProficiency": "beginner", "applicationField": "computer-science", "difficulty": "easy",
        "userId": other["user"]["id"],
    })
    assert response.status_code == 202, response.text
    job = client.get(f"/api/v1/learning-content/generations/{response.json()['jobId']}", headers=headers)
    assert job.status_code == 200 and job.json()["status"] == "completed", job.text
    assert job.json()["content"]["topic"] == "Linear Equations"
    assert job.json()["retrievalTrace"]["expandedNodes"]
    assert job.json()["sources"]
    assert client.get(f"/api/v1/learning-content/generations/{response.json()['jobId']}", headers={"Authorization": f"Bearer {other['accessToken']}"}).status_code == 404
    process_generation_job(response.json()["jobId"])
    db = test_session_factory()
    try:
        lesson = db.get(GeneratedLessonRecord, UUID(job.json()["lessonId"]))
        assert lesson and lesson.user_id == UUID(created["user"]["id"])
        assert str(lesson.topic_id) == topic_id and str(lesson.unit_id) == unit_id
        assert lesson.generation_strategy == "kg-rag"
        assert db.scalar(select(func.count(GeneratedLessonRecord.id))) == 1
    finally:
        db.close()
    topic_lessons = client.get(f"/api/v1/learning-content/topics/{topic_id}/lessons", headers=headers)
    assert topic_lessons.status_code == 200, topic_lessons.text
    assert topic_lessons.json()[0]["unitId"] == unit_id
    assert topic_lessons.json()[0]["unitTitle"] == "Solving Equations"


def test_missing_knowledge_base_is_a_failed_job_not_an_invalid_lesson(client, test_session_factory, monkeypatch):
    from app.ai import content_generation

    monkeypatch.setattr(content_generation, "SessionLocal", test_session_factory)
    monkeypatch.setattr(settings, "llm_provider", "mock")
    session_response = client.post("/api/v1/auth/register", json={"fullName": "New Student", "username": "newstudent3", "email": "newstudent3@example.com", "password": "correct horse battery"})
    assert session_response.status_code == 201, session_response.text
    session = session_response.json()
    result = client.post("/api/v1/learning-content/generations", headers={"Authorization": f"Bearer {session['accessToken']}"}, json={
        "topic": "Algebra", "englishProficiency": "intermediate", "applicationField": "civil-engineering", "difficulty": "medium",
    })
    assert result.status_code == 202
    job = client.get(f"/api/v1/learning-content/generations/{result.json()['jobId']}", headers={"Authorization": f"Bearer {session['accessToken']}"}).json()
    assert job["status"] == "failed"
    assert job["error"]["code"] == "knowledge_base_empty"
    db = test_session_factory()
    try:
        assert db.scalar(select(func.count(GeneratedLessonRecord.id))) == 0
    finally:
        db.close()


def test_admin_allowlist_review_endpoint_records_validation_scores(client, test_session_factory, monkeypatch):
    response = client.post("/api/v1/auth/register", json={"fullName": "Graph Reviewer", "username": "graphreviewer", "email": "graphreviewer@example.com", "password": "correct horse battery"})
    assert response.status_code == 201
    session = response.json()
    headers = {"Authorization": f"Bearer {session['accessToken']}"}
    assert client.get("/api/v1/admin/knowledge-base/triples", headers=headers).status_code == 403
    monkeypatch.setattr(settings, "kg_admin_user_ids", session["user"]["id"])

    db = test_session_factory()
    try:
        document = ContentDocument(title="Lecture", description="", source_type="txt", source_reference="lecture.txt", document_metadata={})
        db.add(document)
        db.flush()
        chunk = ContentChunk(document_id=document.id, chunk_index=0, content="Equations use inverse operations.", embedding=None, embedding_model=None, chunk_metadata={})
        db.add(chunk)
        db.flush()
        triple = ExtractedTriple(entity1="Linear Equations", relationship="requires", entity2="Arithmetic", context="Equations use inverse operations.", source_chunk_id=chunk.id, status="pending")
        db.add(triple)
        db.commit()
        triple_id = str(triple.id)
    finally:
        db.close()

    pending = client.get("/api/v1/admin/knowledge-base/triples", headers=headers)
    assert pending.status_code == 200 and pending.json()[0]["source"]["sourceReference"] == "lecture.txt"
    reviewed = client.post(f"/api/v1/admin/knowledge-base/triples/{triple_id}/review", headers=headers, json={
        "status": "approved", "notes": "Supported by the excerpt.", "precision": 5,
        "completeness": 4, "pedagogicalRelevance": 5,
    })
    assert reviewed.status_code == 200, reviewed.text
    assert reviewed.json()["status"] == "approved"
    db = test_session_factory()
    try:
        saved = db.get(ExtractedTriple, UUID(triple_id))
        assert saved.review_scores == {"precision": 5, "completeness": 4, "pedagogicalRelevance": 5}
        assert db.scalar(select(func.count(KnowledgeGraphRelationship.id))) == 1
    finally:
        db.close()


def test_stale_processing_jobs_are_requeued_after_the_worker_lease(test_session_factory, monkeypatch):
    monkeypatch.setattr(settings, "llm_timeout", 1.0)
    monkeypatch.setattr(settings, "llm_max_retries", 0)
    db = test_session_factory()
    try:
        user = User(email="worker@example.test", username="workeruser", display_name="Worker", password_hash=None, preferences={}, character={})
        db.add(user)
        db.flush()
        job = GenerationJob(user_id=user.id, request_preferences={"topic": "Algebra"}, status="processing", started_at=datetime.now(timezone.utc) - timedelta(hours=1))
        db.add(job)
        db.commit()
        _recover_stale_jobs(db)
        db.refresh(job)
        assert job.status == "queued"
        assert job.started_at is None
    finally:
        db.close()


def test_inference_timeout_is_classified_and_retried_only_as_configured(monkeypatch):
    import httpx

    monkeypatch.setattr(settings, "llm_max_retries", 0)

    def timeout(*args, **kwargs):
        raise httpx.ReadTimeout("timed out")

    monkeypatch.setattr(httpx, "post", timeout)
    provider = OpenAICompatibleLLMProvider(settings)
    with pytest.raises(ProviderTimeout):
        provider.generate("prompt")


def test_invalid_structured_response_is_retried_and_validated(monkeypatch):
    import json
    import httpx

    valid = {
        "topic": "Linear Equations", "difficulty": "easy", "learningObjectives": ["Solve an equation."],
        "introduction": "An equation states two expressions are equal.",
        "sections": [{"heading": "Balance", "explanation": "Keep both sides equal."}],
        "workedExamples": [{"title": "Example", "problem": "x + 1 = 2", "steps": [
            {"stepNumber": 1, "explanation": "Subtract one.", "equation": "x = 2 - 1", "result": "x = 1"},
        ], "finalAnswer": "x = 1"}],
        "keyTakeaways": ["Use the same operation on both sides."],
    }
    replies = ["not json", json.dumps(valid)]

    class Response:
        status_code = 200

        def __init__(self, content):
            self.content = content

        def raise_for_status(self):
            return None

        def json(self):
            return {"choices": [{"message": {"content": self.content}}]}

    def post(*args, **kwargs):
        return Response(replies.pop(0))

    monkeypatch.setattr(settings, "llm_max_retries", 1)
    monkeypatch.setattr(httpx, "post", post)
    content = OpenAICompatibleLLMProvider(settings).generate_structured("lesson prompt", GeneratedLesson)
    assert content.topic == "Linear Equations"
    assert not replies

    replies.extend(["{}", "{}"])
    with pytest.raises(ProviderError):
        OpenAICompatibleLLMProvider(settings).generate_structured("lesson prompt", GeneratedLesson)


def test_embedding_model_changes_are_recorded_per_index(test_session_factory):
    db = test_session_factory()
    try:
        embeddings, _, chunk, nodes = _add_graph(db)
        assert chunk.embedding_model == embeddings.model_name
        assert all(node.embedding_model == embeddings.model_name for node in nodes)
        assert len(chunk.embedding) == settings.embedding_dimensions
    finally:
        db.close()
