"""Version-one API; handlers validate/authorize and delegate scoring to domain helpers."""

from datetime import datetime, timedelta, timezone
import re
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, status
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session, selectinload

from app.api.dependencies import get_current_user
from app.api.content import content_api
from app.ai.socratic_tutor import respond_to_math_question
from app.ai.providers import ProviderError, get_llm_provider
from app.core.config import settings
from app.core.google_auth import GoogleIdentityUnavailable, verify_google_id_token
from app.core.security import decode_token, hash_password, issue_token, verify_password
from app.db.session import get_db
from app.models import Assessment, AssessmentAttempt, FriendLink, FriendRequest, Lesson, LessonCompletion, Question, SubmittedAnswer, Topic, TopicMastery, Unit, User
from app.models.user import RefreshSession, TutorMessage
from app.schemas import AnswerSubmission, AssessmentResult, AssessmentOut, GoogleAuthRequest, LessonOut, LoginRequest, PublicUserOut, QuestionOut, RefreshRequest, TokenPair, TopicOut, TutorMessageIn, TutorMessageOut, UnitOut, UserCreate, UserOut, UserUpdate

api = APIRouter()
api.include_router(content_api)


def _token_pair(db: Session, user: User, *, is_new_user: bool = False) -> TokenPair:
    access, _, _ = issue_token(str(user.id), "access", timedelta(minutes=settings.jwt_access_token_minutes))
    refresh, jti, expires = issue_token(str(user.id), "refresh", timedelta(days=settings.jwt_refresh_token_days))
    db.add(RefreshSession(jti=jti, user_id=user.id, expires_at=expires))
    db.commit()
    return TokenPair(user=UserOut.model_validate(user), access_token=access, refresh_token=refresh, is_new_user=is_new_user)


def _public_question(q: Question) -> QuestionOut:
    # answer_key and explanatory feedback are intentionally withheld until scoring.
    return QuestionOut(id=q.id, type=q.question_type, question=q.prompt, options=q.options, points=q.points)


@api.post("/auth/register", response_model=TokenPair, status_code=201)
def register(payload: UserCreate, db: Session = Depends(get_db)):
    if db.scalar(select(User).where((User.email == payload.email.lower()) | (User.username == payload.username))):
        raise HTTPException(409, "Email or username is already registered")
    user = User(email=payload.email.lower(), username=payload.username, display_name=payload.full_name, password_hash=hash_password(payload.password), preferences={"learningTopics": [], "currentLevel": "beginner", "dailyGoalMinutes": 10, "contentDifficulty": "medium", "notificationsEnabled": True, "soundEnabled": True, "animationsEnabled": True}, character={"characterId": "lumi_default", "outfit": "outfit_default", "accessory": "none", "background": "bg_default", "expression": "happy"})
    db.add(user)
    db.commit()
    db.refresh(user)
    return _token_pair(db, user, is_new_user=True)


@api.post("/auth/login", response_model=TokenPair)
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == payload.email.lower()))
    if not user or not user.password_hash or not verify_password(payload.password, user.password_hash):
        raise HTTPException(401, "Invalid email or password")
    return _token_pair(db, user)


def _google_username(db: Session, email: str) -> str:
    local_part = email.split("@", 1)[0]
    base = re.sub(r"[^A-Za-z0-9_]+", "_", local_part).strip("_").lower() or "learner"
    base = base[:34]
    if len(base) < 3:
        base = (base + "learner")[:34]
    candidate = base
    suffix = 1
    while db.scalar(select(User.id).where(func.lower(User.username) == candidate.lower())):
        candidate = f"{base[:34 - len(str(suffix)) - 1]}_{suffix}"
        suffix += 1
    return candidate


@api.post("/auth/google", response_model=TokenPair)
def login_with_google(payload: GoogleAuthRequest, db: Session = Depends(get_db)):
    try:
        claims = verify_google_id_token(payload.id_token, settings.configured_google_client_ids)
    except GoogleIdentityUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(401, str(exc)) from exc

    google_sub = claims["sub"]
    email = claims["email"].strip().lower()
    user = db.scalar(select(User).where(User.google_sub == google_sub))
    is_new_user = False

    if user:
        # Google `sub` is the stable identity. Keep the local email current when it
        # changes, unless another account already owns the new verified address.
        email_owner = db.scalar(select(User).where(User.email == email, User.id != user.id))
        if email_owner:
            raise HTTPException(409, "This Google email is already linked to another account")
        user.email = email
    else:
        user = db.scalar(select(User).where(User.email == email))
        if user:
            if user.google_sub and user.google_sub != google_sub:
                raise HTTPException(409, "This email is already linked to another Google account")
            user.google_sub = google_sub
        else:
            full_name = (claims.get("name") or email.split("@", 1)[0]).strip()[:120]
            user = User(
                email=email,
                username=_google_username(db, email),
                display_name=full_name or "Learner",
                password_hash=None,
                google_sub=google_sub,
                preferences={"learningTopics": [], "currentLevel": "beginner", "dailyGoalMinutes": 10, "contentDifficulty": "medium", "notificationsEnabled": True, "soundEnabled": True, "animationsEnabled": True},
                character={"characterId": "lumi_default", "outfit": "outfit_default", "accessory": "none", "background": "bg_default", "expression": "happy"},
            )
            db.add(user)
            is_new_user = True

    db.commit()
    db.refresh(user)
    return _token_pair(db, user, is_new_user=is_new_user)


@api.post("/auth/refresh", response_model=TokenPair)
def refresh(payload: RefreshRequest, db: Session = Depends(get_db)):
    try:
        claims = decode_token(payload.refresh_token)
        if claims.get("type") != "refresh":
            raise ValueError("Refresh token required")
        session = db.get(RefreshSession, claims["jti"])
        if not session or session.revoked:
            raise ValueError("Refresh token revoked")
        session.revoked = True
        user = db.get(User, UUID(claims["sub"]))
        if not user:
            raise ValueError("Unknown user")
        db.flush()
        return _token_pair(db, user)
    except (ValueError, KeyError, TypeError):
        db.rollback()
        raise HTTPException(401, "Invalid or expired refresh token")


@api.post("/auth/logout", status_code=204)
def logout(payload: RefreshRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        claims = decode_token(payload.refresh_token)
        if claims.get("type") == "refresh" and claims.get("sub") == str(user.id):
            session = db.get(RefreshSession, claims.get("jti"))
            if session:
                session.revoked = True
                db.commit()
    except ValueError:
        pass


@api.get("/users/me", response_model=UserOut)
def get_me(user: User = Depends(get_current_user)):
    return user


@api.patch("/users/me", response_model=UserOut)
def patch_me(payload: UserUpdate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    changes = payload.model_dump(exclude_unset=True)
    for field in ("preferences", "character"):
        if field in changes:
            setattr(user, field, {**(getattr(user, field) or {}), **(changes.pop(field) or {})})
            if field == "preferences":
                values = user.preferences
                for preference in ("profileVisibility", "friendRequestsEnabled", "showOnlineStatus"):
                    if preference in values:
                        column = {"profileVisibility": "profile_visibility", "friendRequestsEnabled": "friend_requests_enabled", "showOnlineStatus": "show_online_status"}[preference]
                        setattr(user, column, values[preference])
    if "username" in changes and db.scalar(select(User).where(User.username == changes["username"], User.id != user.id)):
        raise HTTPException(409, "Username is already in use")
    for field, value in changes.items():
        setattr(user, field, value)
    db.commit()
    db.refresh(user)
    return user


@api.get("/users/{user_id}", response_model=PublicUserOut)
def get_public_user(user_id: UUID, viewer: User = Depends(get_current_user), db: Session = Depends(get_db)):
    target = db.get(User, user_id)
    if not target:
        raise HTTPException(404, "User not found")
    if target.id != viewer.id and target.profile_visibility != "public":
        raise HTTPException(404, "User not found")
    return target


@api.get("/topics")
def list_topics(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    topics = db.scalars(select(Topic).options(selectinload(Topic.units).selectinload(Unit.lessons)).order_by(Topic.order)).all()
    result = []
    for topic in topics:
        mastery = db.scalar(select(TopicMastery).where(TopicMastery.user_id == user.id, TopicMastery.topic_id == topic.id))
        levels = []
        for unit in topic.units:
            lesson = unit.lessons[0] if unit.lessons else None
            done = bool(lesson and db.scalar(select(LessonCompletion.id).where(LessonCompletion.user_id == user.id, LessonCompletion.lesson_id == lesson.id)))
            assessment = db.scalar(select(Assessment).where(Assessment.unit_id == unit.id))
            levels.append({"id": str(unit.id), "courseId": str(topic.id), "title": unit.title, "description": unit.description, "order": unit.order, "xpReward": lesson.xp_reward if lesson else 0, "isLocked": False, "progress": 100 if done else 0, "testAvailable": assessment is not None, "testCompleted": False, "testBestScore": None, "lessonId": str(lesson.id) if lesson else None, "assessmentId": str(assessment.id) if assessment else None})
        result.append({"id": str(topic.id), "title": topic.title, "description": topic.description, "icon": topic.icon, "color": topic.color, "progress": int((mastery.mastery if mastery else 0) * 100), "currentLevelId": levels[0]["id"] if levels else None, "levels": levels})
    return result


@api.get("/topics/{topic_id}")
def get_topic(topic_id: UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    topics = list_topics(user, db)
    topic = next((item for item in topics if item["id"] == str(topic_id)), None)
    if not topic:
        raise HTTPException(404, "Mathematics topic not found")
    return topic


@api.get("/math-topics", response_model=list[TopicOut])
def get_topics_catalog(_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return db.scalars(select(Topic).order_by(Topic.order)).all()


@api.get("/topics/{topic_id}/units", response_model=list[UnitOut])
def get_units(topic_id: UUID, _user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return db.scalars(select(Unit).where(Unit.topic_id == topic_id).order_by(Unit.order)).all()


@api.get("/units/{unit_id}/lessons", response_model=list[LessonOut])
def get_unit_lessons(unit_id: UUID, _user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    lessons = db.scalars(select(Lesson).options(selectinload(Lesson.questions)).where(Lesson.unit_id == unit_id).order_by(Lesson.order)).all()
    return [LessonOut(id=item.id, unit_id=item.unit_id, title=item.title, difficulty=item.difficulty, content=item.content, xp_reward=item.xp_reward, questions=[_public_question(q) for q in item.questions]) for item in lessons]


@api.get("/lessons/{lesson_id}", response_model=LessonOut)
def get_lesson(lesson_id: UUID, _user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    lesson = db.scalar(select(Lesson).options(selectinload(Lesson.questions)).where(Lesson.id == lesson_id))
    if not lesson:
        raise HTTPException(404, "Lesson not found")
    return LessonOut(id=lesson.id, unit_id=lesson.unit_id, title=lesson.title, difficulty=lesson.difficulty, content=lesson.content, xp_reward=lesson.xp_reward, questions=[_public_question(q) for q in lesson.questions])


def _score_attempt(user: User, assessment: Assessment, questions: list[Question], payload: AnswerSubmission, db: Session, reward_override: int | None = None, idempotency_key: str | None = None) -> AssessmentResult:
    if idempotency_key:
        existing = db.scalar(select(AssessmentAttempt).where(AssessmentAttempt.user_id == user.id, AssessmentAttempt.idempotency_key == idempotency_key))
        if existing:
            return AssessmentResult(attempt_id=existing.id, assessment_id=existing.assessment_id, score=existing.score, correct_answers=existing.score, incorrect_answers=max(0, len(questions) - existing.score), total_questions=len(questions), accuracy=round(existing.accuracy), xp_earned=existing.xp_earned, time_taken_seconds=existing.time_taken_seconds, passed=existing.passed, pass_threshold=assessment.pass_threshold, areas_for_improvement=[])
    correct = 0
    ids = {q.id for q in questions}
    if any(question_id not in ids for question_id in payload.answers):
        raise HTTPException(422, "Submission contains a question outside this assessment")
    attempt = AssessmentAttempt(user_id=user.id, assessment_id=assessment.id, score=0, accuracy=0, passed=False, xp_earned=0, time_taken_seconds=payload.time_taken_seconds, idempotency_key=idempotency_key)
    db.add(attempt)
    db.flush()
    areas: set[str] = set()
    for q in questions:
        answer = payload.answers.get(q.id)
        is_correct = answer == q.answer_key.get("answer")
        correct += int(is_correct)
        if not is_correct:
            areas.add(q.lesson.title if q.lesson else "Review this topic")
        db.add(SubmittedAnswer(attempt_id=attempt.id, question_id=q.id, answer=answer, is_correct=is_correct))
    total = len(questions)
    accuracy = round((correct / total) * 100) if total else 0
    passed = accuracy >= assessment.pass_threshold
    xp = reward_override if reward_override is not None else correct * 15
    attempt.score, attempt.accuracy, attempt.passed, attempt.xp_earned = correct, accuracy, passed, xp
    user.xp += xp
    _record_learning_day(user)
    # This baseline is intentionally transparent: mastery is the mean of the latest five
    # assessment accuracies for each affected topic, rather than an opaque ML prediction.
    affected_topics = {q.lesson.unit.topic_id for q in questions if q.lesson and q.lesson.unit}
    for topic_id in affected_topics:
        mastery = db.scalar(select(TopicMastery).where(TopicMastery.user_id == user.id, TopicMastery.topic_id == topic_id))
        if mastery is None:
            mastery = TopicMastery(user_id=user.id, topic_id=topic_id, attempts=0, correct_answers=0, mastery=0.0, recent_accuracy=[])
            db.add(mastery)
        recent = (mastery.recent_accuracy or []) + [accuracy]
        mastery.recent_accuracy = recent[-5:]
        mastery.attempts += 1
        mastery.correct_answers += correct
        mastery.mastery = sum(mastery.recent_accuracy) / (100 * len(mastery.recent_accuracy))
    db.commit()
    db.refresh(attempt)
    return AssessmentResult(attempt_id=attempt.id, assessment_id=assessment.id, score=correct, correct_answers=correct, incorrect_answers=total-correct, total_questions=total, accuracy=accuracy, xp_earned=xp, time_taken_seconds=payload.time_taken_seconds, passed=passed, pass_threshold=assessment.pass_threshold, areas_for_improvement=sorted(areas))


def _record_learning_day(user: User) -> None:
    """Maintain a UTC-day streak once per calendar day; repeated same-day work is idempotent."""
    today = datetime.now(timezone.utc).date()
    if user.last_active_date == today:
        return
    user.streak = user.streak + 1 if user.last_active_date == today - timedelta(days=1) else 1
    user.longest_streak = max(user.longest_streak, user.streak)
    user.last_active_date = today


@api.get("/units/{unit_id}/assessment", response_model=AssessmentOut)
def get_assessment(unit_id: UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    assessment = db.scalar(select(Assessment).where(Assessment.unit_id == unit_id))
    if not assessment:
        raise HTTPException(404, "No assessment is available for this unit")
    qids = [UUID(qid) for qid in assessment.question_ids]
    questions = sorted(db.scalars(select(Question).where(Question.id.in_(qids))).all(), key=lambda question: question.order) if qids else []
    return AssessmentOut(id=assessment.id, unit_id=unit_id, title=assessment.title, question_count=len(questions), pass_threshold=assessment.pass_threshold, time_limit_minutes=assessment.time_limit_minutes, questions=[_public_question(q) for q in questions])


@api.post("/assessments/{assessment_id}/attempts", response_model=AssessmentResult)
def submit_assessment(assessment_id: UUID, payload: AnswerSubmission, idempotency_key: str = Header(..., alias="Idempotency-Key", min_length=8, max_length=80), user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    assessment = db.get(Assessment, assessment_id)
    if not assessment:
        raise HTTPException(404, "Assessment not found")
    qids = [UUID(qid) for qid in assessment.question_ids]
    questions = sorted(db.scalars(select(Question).options(selectinload(Question.lesson)).where(Question.id.in_(qids))).all(), key=lambda question: question.order) if qids else []
    return _score_attempt(user, assessment, questions, payload, db, idempotency_key=idempotency_key)


@api.post("/lessons/{lesson_id}/submit", response_model=AssessmentResult)
def submit_lesson(lesson_id: UUID, payload: AnswerSubmission, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    lesson = db.scalar(select(Lesson).options(selectinload(Lesson.questions)).where(Lesson.id == lesson_id))
    if not lesson:
        raise HTTPException(404, "Lesson not found")
    # Lesson completions use a per-lesson assessment record so retries are auditable.
    assessment = db.scalar(select(Assessment).where(Assessment.unit_id == lesson.unit_id, Assessment.title == lesson.title))
    if not assessment:
        assessment = Assessment(unit_id=lesson.unit_id, title=lesson.title, pass_threshold=0, question_ids=[str(q.id) for q in lesson.questions])
        db.add(assessment)
        db.flush()
    completed = db.scalar(select(LessonCompletion).where(LessonCompletion.user_id == user.id, LessonCompletion.lesson_id == lesson.id))
    reward = 0 if completed else (lesson.xp_reward if payload.answers else 0)
    if not completed:
        db.add(LessonCompletion(user_id=user.id, lesson_id=lesson.id))
        _record_learning_day(user)
    return _score_attempt(user, assessment, lesson.questions, payload, db, reward_override=reward)


@api.get("/users/me/mastery")
def get_mastery(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(TopicMastery).where(TopicMastery.user_id == user.id)).all()
    return [{"topic_id": str(row.topic_id), "attempts": row.attempts, "mastery": row.mastery, "accuracy": row.recent_accuracy} for row in rows]


@api.get("/learner-model/recommendation")
def get_recommendation(topic_id: UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    topic = db.get(Topic, topic_id)
    if not topic:
        raise HTTPException(404, "Mathematics topic not found")
    mastery = db.scalar(select(TopicMastery).where(TopicMastery.user_id == user.id, TopicMastery.topic_id == topic_id))
    recent = mastery.recent_accuracy if mastery else []
    accuracy = sum(recent) / len(recent) if recent else None
    # Baseline is intentionally explainable and tunable for the FYP evaluation.
    difficulty = "medium" if accuracy is None else "easy" if accuracy < 60 else "hard" if accuracy >= 85 else "medium"
    return {"topicId": str(topic_id), "topic": topic.title, "difficulty": difficulty, "accuracy": accuracy, "reason": "Start at the learner's selected baseline." if accuracy is None else "Recent accuracy below 60%: review foundational practice." if accuracy < 60 else "Recent accuracy at least 85%: try a harder activity." if accuracy >= 85 else "Recent accuracy is in the 60–84% practice range.", "method": "Rule-based rolling average of up to five recent attempts."}


@api.get("/users/me/progress")
def get_progress(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    attempts = db.scalars(select(AssessmentAttempt).where(AssessmentAttempt.user_id == user.id).order_by(AssessmentAttempt.submitted_at.desc()).limit(100)).all()
    completions = db.scalars(select(LessonCompletion).where(LessonCompletion.user_id == user.id).order_by(LessonCompletion.completed_at.desc()).limit(100)).all()
    return {"attempts": [{"attemptId": str(item.id), "assessmentId": str(item.assessment_id), "score": item.score, "accuracy": item.accuracy, "passed": item.passed, "xpEarned": item.xp_earned, "submittedAt": item.submitted_at} for item in attempts], "completedLessons": [{"lessonId": str(item.lesson_id), "completedAt": item.completed_at} for item in completions]}


@api.get("/users/me/stats")
def get_stats(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    attempts = db.scalars(select(AssessmentAttempt).where(AssessmentAttempt.user_id == user.id)).all()
    answer_rows = db.execute(select(SubmittedAnswer.is_correct).join(AssessmentAttempt).where(AssessmentAttempt.user_id == user.id)).all()
    correct = sum(1 for (is_correct,) in answer_rows if is_correct)
    completed_lessons = db.scalar(select(func.count(LessonCompletion.id)).where(LessonCompletion.user_id == user.id)) or 0
    return {"totalXP": user.xp, "level": max(1, user.xp // 200 + 1), "currentStreak": user.streak, "longestStreak": user.longest_streak, "activeDays": [], "lessonsCompleted": completed_lessons, "testsCompleted": len(attempts), "correctAnswers": correct, "incorrectAnswers": len(answer_rows) - correct, "totalStudyTimeMinutes": sum(a.time_taken_seconds for a in attempts) // 60, "weeklyActivity": [{"day": day, "minutes": 0} for day in ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]]}


@api.get("/users/{user_id}/stats")
def get_public_stats(user_id: UUID, viewer: User = Depends(get_current_user), db: Session = Depends(get_db)):
    target = db.get(User, user_id)
    if not target or (target.id != viewer.id and target.profile_visibility != "public"):
        raise HTTPException(404, "User not found")
    attempts = db.scalars(select(AssessmentAttempt).where(AssessmentAttempt.user_id == target.id)).all()
    completions = db.scalar(select(func.count(LessonCompletion.id)).where(LessonCompletion.user_id == target.id)) or 0
    return {"totalXP": target.xp, "level": max(1, target.xp // 200 + 1), "currentStreak": target.streak, "longestStreak": target.longest_streak, "activeDays": [], "lessonsCompleted": completions, "testsCompleted": len(attempts), "correctAnswers": 0, "incorrectAnswers": 0, "totalStudyTimeMinutes": sum(a.time_taken_seconds for a in attempts) // 60, "weeklyActivity": []}


@api.get("/users/me/achievements")
def get_achievements(_user: User = Depends(get_current_user)):
    # UI-compatible empty state; achievement rules can be added without granting client-side rewards.
    return []


def _social_user(user: User) -> dict:
    """Return fields used by social cards without exposing email or preferences."""
    return {"id": str(user.id), "username": user.username, "displayName": user.display_name, "bio": user.bio, "character": user.character, "xp": user.xp, "streak": user.streak, "level": max(1, user.xp // 200 + 1), "friendsCount": 0, "isOnline": False, "createdAt": user.created_at}


@api.get("/friends")
def get_friends(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    links = db.scalars(select(FriendLink).where(FriendLink.user_id == user.id)).all()
    rows = [db.get(User, link.friend_id) for link in links]
    return [{"id": str(link.id), "userId": str(friend.id), "user": _social_user(friend), "status": "friend", "since": link.created_at, "mutualFriends": 0} for link, friend in zip(links, rows) if friend]


@api.get("/friends/requests")
def get_friend_requests(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    requests = db.scalars(select(FriendRequest).where(FriendRequest.to_user_id == user.id, FriendRequest.status == "pending")).all()
    return [{"id": str(item.id), "fromUser": _social_user(db.get(User, item.from_user_id)), "toUserId": str(item.to_user_id), "createdAt": item.created_at} for item in requests]


@api.get("/friends/search")
def search_users(q: str = "", viewer: User = Depends(get_current_user), db: Session = Depends(get_db)):
    query = select(User).where(User.id != viewer.id, User.profile_visibility == "public")
    if q.strip():
        pattern = f"%{q.strip()}%"
        query = query.where((User.username.ilike(pattern)) | (User.display_name.ilike(pattern)))
    return [_social_user(item) for item in db.scalars(query.order_by(User.xp.desc()).limit(25)).all()]


@api.post("/friends/requests", status_code=201)
def send_friend_request(payload: dict, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        target_id = UUID(str(payload["userId"]))
    except (ValueError, KeyError):
        raise HTTPException(422, "A valid userId is required")
    target = db.get(User, target_id)
    if not target or target_id == user.id or target.profile_visibility != "public":
        raise HTTPException(404, "User not found")
    if not target.friend_requests_enabled:
        raise HTTPException(403, "This user does not accept friend requests")
    if db.scalar(select(FriendLink.id).where(FriendLink.user_id == user.id, FriendLink.friend_id == target_id)):
        raise HTTPException(409, "You are already friends")
    existing = db.scalar(select(FriendRequest).where(FriendRequest.from_user_id == user.id, FriendRequest.to_user_id == target_id, FriendRequest.status == "pending"))
    if existing:
        return {"id": str(existing.id), "status": existing.status}
    item = FriendRequest(from_user_id=user.id, to_user_id=target_id)
    db.add(item)
    db.commit()
    db.refresh(item)
    return {"id": str(item.id), "status": item.status}


@api.post("/friends/requests/{request_id}/accept", status_code=204)
def accept_friend_request(request_id: UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    item = db.get(FriendRequest, request_id)
    if not item or item.to_user_id != user.id or item.status != "pending":
        raise HTTPException(404, "Friend request not found")
    item.status = "accepted"
    db.add_all([FriendLink(user_id=user.id, friend_id=item.from_user_id), FriendLink(user_id=item.from_user_id, friend_id=user.id)])
    db.commit()


@api.post("/friends/requests/{request_id}/reject", status_code=204)
def reject_friend_request(request_id: UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    item = db.get(FriendRequest, request_id)
    if not item or item.to_user_id != user.id or item.status != "pending":
        raise HTTPException(404, "Friend request not found")
    item.status = "rejected"
    db.commit()


@api.delete("/friends/{friend_user_id}", status_code=204)
def remove_friend(friend_user_id: UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    db.execute(delete(FriendLink).where(((FriendLink.user_id == user.id) & (FriendLink.friend_id == friend_user_id)) | ((FriendLink.user_id == friend_user_id) & (FriendLink.friend_id == user.id))))
    db.commit()


@api.get("/leaderboard")
def get_leaderboard(tab: str = "global", user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    query = select(User).where(User.profile_visibility == "public")
    if tab == "friends":
        friend_ids = db.scalars(select(FriendLink.friend_id).where(FriendLink.user_id == user.id)).all()
        query = query.where(User.id.in_([*friend_ids, user.id]))
    if tab in {"weekly", "monthly"}:
        from datetime import datetime, timedelta, timezone
        cutoff = datetime.now(timezone.utc) - timedelta(days=7 if tab == "weekly" else 30)
        totals = db.execute(select(AssessmentAttempt.user_id, AssessmentAttempt.xp_earned).where(AssessmentAttempt.submitted_at >= cutoff)).all()
        activity: dict[UUID, int] = {}
        for user_id, points in totals:
            activity[user_id] = activity.get(user_id, 0) + points
        people = [person for person in db.scalars(query).all() if activity.get(person.id, 0) > 0]
        people.sort(key=lambda person: activity[person.id], reverse=True)
        return [{"rank": index + 1, "user": _social_user(person), "xp": activity[person.id], "level": max(1, person.xp // 200 + 1)} for index, person in enumerate(people[:100])]
    people = db.scalars(query.order_by(User.xp.desc()).limit(100)).all()
    return [{"rank": index + 1, "user": _social_user(person), "xp": person.xp, "level": max(1, person.xp // 200 + 1)} for index, person in enumerate(people)]


@api.get("/tutor/conversation", response_model=list[TutorMessageOut])
def get_tutor_history(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(TutorMessage).where(TutorMessage.user_id == user.id).order_by(TutorMessage.created_at)).all()
    return [TutorMessageOut(id=row.id, role=row.role, content=row.content, timestamp=row.created_at) for row in rows]


def _development_tutor_reply(message: str, history: list[TutorMessage] | None = None) -> str:
    """Use the configured text model, with an explicit no-provider fallback for local development."""
    if settings.llm_provider in {"disabled", "mock"}:
        return respond_to_math_question(message)
    transcript = "\n".join(
        f"{'Learner' if item.role == 'user' else 'Tutor'}: {item.content}"
        for item in (history or [])[-12:]
    )
    prompt = (
        "You are a patient Socratic mathematics tutor. Help the learner reason step by step. "
        "Use correct mathematics, ask one focused next-step question when appropriate, and keep the reply concise. "
        "If the learner asks for a direct explanation, explain it clearly rather than withholding help.\n\n"
        f"Recent conversation:\n{transcript or '(new conversation)'}\n\n"
        f"Learner's latest message:\n{message}"
    )
    try:
        reply = get_llm_provider().generate(prompt, max_tokens=700, temperature=0.4)
        return reply.strip() or respond_to_math_question(message)
    except ProviderError:
        return respond_to_math_question(message)


@api.post("/tutor/messages", response_model=TutorMessageOut)
def send_tutor_message(payload: TutorMessageIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    history = db.scalars(
        select(TutorMessage).where(TutorMessage.user_id == user.id)
        .order_by(TutorMessage.created_at.desc()).limit(12)
    ).all()
    history.reverse()
    db.add(TutorMessage(user_id=user.id, role="user", content=payload.message))
    reply = _development_tutor_reply(payload.message, history)
    response = TutorMessage(user_id=user.id, role="assistant", content=reply)
    db.add(response)
    db.commit()
    db.refresh(response)
    return TutorMessageOut(id=response.id, role=response.role, content=response.content, timestamp=response.created_at)
