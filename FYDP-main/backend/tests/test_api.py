"""Auth, ownership, answer-key privacy, and authoritative scoring checks."""

from datetime import timedelta
from uuid import uuid4

from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models import Assessment, Lesson, Question, Topic, Unit, User
from app.core.security import issue_token


def signup(client, username: str, email: str):
    response = client.post("/api/v1/auth/register", json={"fullName": username.title(), "username": username, "email": email, "password": "correct horse battery"})
    assert response.status_code == 201, response.text
    return response.json()


def test_registration_login_and_bearer_protection(client):
    created = signup(client, "learner1", "one@example.com")
    assert created["accessToken"] and created["refreshToken"]
    assert client.get("/api/v1/users/me").status_code == 401
    headers = {"Authorization": f"Bearer {created['accessToken']}"}
    assert client.get("/api/v1/users/me", headers=headers).json()["email"] == "one@example.com"
    assert client.post("/api/v1/auth/login", json={"email": "one@example.com", "password": "correct horse battery"}).status_code == 200


def test_profiles_and_stats_are_scoped_to_authenticated_user(client):
    first = signup(client, "firstuser", "first@example.com")
    second = signup(client, "seconduser", "second@example.com")
    headers = {"Authorization": f"Bearer {first['accessToken']}"}
    assert client.get("/api/v1/users/me/stats", headers=headers).json()["totalXP"] == 0
    assert client.patch("/api/v1/users/me", headers=headers, json={"bio": "Math learner"}).json()["bio"] == "Math learner"
    assert client.get("/api/v1/users/me").status_code == 401
    assert client.get(f"/api/v1/users/{second['user']['id']}", headers=headers).status_code == 200


def test_content_generation_config_is_saved_for_each_authenticated_user(client):
    def create_headers(username: str, email: str) -> dict[str, str]:
        session_gen = client.app.dependency_overrides[get_db]()
        db: Session = next(session_gen)
        try:
            user = User(email=email, username=username, display_name=username.title(), password_hash=None, preferences={}, character={})
            db.add(user)
            db.commit()
            token, _, _ = issue_token(str(user.id), "access", timedelta(minutes=15))
            return {"Authorization": f"Bearer {token}"}
        finally:
            db.close()

    first_headers = create_headers("contentfirst", "contentfirst@example.com")
    second_headers = create_headers("contentsecond", "contentsecond@example.com")
    config = {
        "englishProficiency": "intermediate",
        "applicationField": "civil-engineering",
        "difficulty": "hard",
    }

    saved = client.patch(
        "/api/v1/users/me",
        headers=first_headers,
        json={"preferences": {"contentGenerationConfig": config}},
    )
    assert saved.status_code == 200, saved.text
    reloaded = client.get("/api/v1/users/me", headers=first_headers)
    assert reloaded.json()["preferences"]["contentGenerationConfig"] == config
    assert "contentGenerationConfig" not in client.get("/api/v1/users/me", headers=second_headers).json()["preferences"]

    invalid = client.patch(
        "/api/v1/users/me",
        headers=first_headers,
        json={"preferences": {"contentGenerationConfig": {**config, "difficulty": "expert"}}},
    )
    assert invalid.status_code == 422


def test_assessment_hides_answer_keys_and_scores_idempotently(client):
    session_gen = client.app.dependency_overrides[get_db]()
    db: Session = next(session_gen)
    try:
        user = User(email="student@example.test", username="student", display_name="Student", password_hash="test", preferences={}, character={})
        topic = Topic(slug="algebra", title="Algebra", description="", icon="Calculator", color="#16A34A", order=1)
        unit = Unit(topic=topic, slug="equations", title="Equations", description="", order=1)
        lesson = Lesson(unit=unit, title="One-step equations", difficulty="easy", order=1, content=[], xp_reward=30)
        question = Question(lesson=lesson, prompt="Solve x + 3 = 7", question_type="multiple_choice", options=["4", "5"], answer_key={"answer": "4"}, explanation="Subtract 3.", points=1, order=1)
        db.add_all([user, topic, unit, lesson, question])
        db.flush()
        assessment = Assessment(unit_id=unit.id, title="Check-in", pass_threshold=70, question_ids=[])
        db.add(assessment)
        db.flush()
        assessment.question_ids = [str(question.id)]
        db.commit()
        assessment_id = str(assessment.id)
    finally:
        db.close()
    created = signup(client, "mathstudent", "mathstudent@example.com")
    # Reuse an assessment for the registered learner and verify server-owned scoring.
    response = client.get(f"/api/v1/units/{str(unit.id)}/assessment", headers={"Authorization": f"Bearer {created['accessToken']}"})
    if response.status_code == 404:
        # The in-memory catalog row is constructed before the request; this branch keeps errors visible.
        raise AssertionError(response.text)
    question_row = response.json()["questions"][0]
    assert "answerKey" not in question_row and "correctAnswer" not in question_row
    body = {"answers": {question_row["id"]: "4"}, "timeTakenSeconds": 15}
    headers = {"Authorization": f"Bearer {created['accessToken']}", "Idempotency-Key": "test-assessment-once"}
    first = client.post(f"/api/v1/assessments/{assessment_id}/attempts", json=body, headers=headers)
    assert first.status_code == 200, first.text
    second = client.post(f"/api/v1/assessments/{assessment_id}/attempts", json=body, headers=headers)
    assert second.status_code == 200
    assert first.json()["attemptId"] == second.json()["attemptId"]
    assert client.get("/api/v1/users/me/stats", headers=headers).json()["totalXP"] == first.json()["xpEarned"]


def test_refresh_token_rotates_and_rejects_reuse(client):
    session = signup(client, "refreshuser", "refresh@example.com")
    first = session["refreshToken"]
    rotated = client.post("/api/v1/auth/refresh", json={"refreshToken": first})
    assert rotated.status_code == 200
    assert rotated.json()["refreshToken"] != first
    assert client.post("/api/v1/auth/refresh", json={"refreshToken": first}).status_code == 401
