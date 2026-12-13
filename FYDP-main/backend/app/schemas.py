"""Validated request and response shapes. Public question schemas deliberately omit answer keys."""

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

import re

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


def to_camel(value: str) -> str:
    return re.sub(r"_([a-z])", lambda match: match.group(1).upper(), value)


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True, alias_generator=to_camel, populate_by_name=True)


class UserCreate(BaseModel):
    email: EmailStr
    username: str = Field(min_length=3, max_length=40, pattern=r"^[A-Za-z0-9_]+$")
    full_name: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=8, max_length=128)

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class ContentGenerationConfig(BaseModel):
    english_proficiency: Literal["beginner", "intermediate", "advanced"]
    application_field: Literal["computer-science", "civil-engineering", "electrical-engineering"]
    difficulty: Literal["easy", "medium", "hard"]

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class ContentGenerationRequest(BaseModel):
    topic: str = Field(min_length=2, max_length=240)
    topic_id: UUID | None = None
    unit_id: UUID | None = None
    english_proficiency: Literal["beginner", "intermediate", "advanced"]
    application_field: Literal["computer-science", "civil-engineering", "electrical-engineering"]
    difficulty: Literal["easy", "medium", "hard"]

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, str_strip_whitespace=True)


class TripleReviewRequest(BaseModel):
    status: Literal["approved", "rejected"]
    notes: str = Field(default="", max_length=4000)
    precision: int = Field(ge=1, le=5)
    completeness: int = Field(ge=1, le=5)
    pedagogical_relevance: int = Field(ge=1, le=5)

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class ColabChunkEmbedding(BaseModel):
    chunk_index: int = Field(ge=0)
    page_number: int | None = Field(default=None, ge=1)
    content: str = Field(min_length=1, max_length=20000)
    embedding: list[float] = Field(min_length=1, max_length=2000)
    metadata: dict[str, Any] = Field(default_factory=dict)

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class ColabKnowledgeBatch(BaseModel):
    document_key: str = Field(pattern=r"^[a-f0-9]{64}$")
    title: str = Field(min_length=1, max_length=240)
    description: str = Field(default="", max_length=4000)
    filename: str = Field(min_length=1, max_length=500)
    document_metadata: dict[str, Any] = Field(default_factory=dict)
    embedding_model: str = Field(min_length=1, max_length=200)
    chunks: list[ColabChunkEmbedding] = Field(min_length=1, max_length=16)
    final_batch: bool = False
    total_chunks: int | None = Field(default=None, ge=1)

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)

    @field_validator("chunks")
    @classmethod
    def require_unique_chunk_indices(cls, chunks: list[ColabChunkEmbedding]) -> list[ColabChunkEmbedding]:
        indices = [chunk.chunk_index for chunk in chunks]
        if len(indices) != len(set(indices)):
            raise ValueError("A batch cannot contain duplicate chunk indices")
        return chunks

    @field_validator("total_chunks")
    @classmethod
    def require_total_for_final_batch(cls, total: int | None, info):
        if info.data.get("final_batch") and total is None:
            raise ValueError("totalChunks is required for the final batch")
        if not info.data.get("final_batch") and total is not None:
            raise ValueError("totalChunks is only accepted on the final batch")
        return total


class UserUpdate(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=120)
    username: str | None = Field(default=None, min_length=3, max_length=40)
    bio: str | None = Field(default=None, max_length=500)
    profile_visibility: Literal["public", "private"] | None = None
    friend_requests_enabled: bool | None = None
    show_online_status: bool | None = None
    preferences: dict[str, Any] | None = None
    character: dict[str, Any] | None = None

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)

    @field_validator("preferences")
    @classmethod
    def validate_content_generation_config(cls, preferences: dict[str, Any] | None) -> dict[str, Any] | None:
        if preferences is None:
            return preferences
        config = preferences.get("contentGenerationConfig", preferences.get("content_generation_config"))
        if config is not None:
            ContentGenerationConfig.model_validate(config)
        return preferences


class LoginRequest(BaseModel):
    email: EmailStr
    password: str

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class GoogleAuthRequest(BaseModel):
    id_token: str = Field(min_length=1, max_length=8192)

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class RefreshRequest(BaseModel):
    refresh_token: str

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class UserOut(ORMModel):
    id: UUID
    username: str
    display_name: str
    email: EmailStr
    bio: str
    profile_visibility: str
    friend_requests_enabled: bool
    show_online_status: bool
    preferences: dict[str, Any]
    character: dict[str, Any]
    xp: int
    streak: int
    longest_streak: int
    created_at: datetime


class PublicUserOut(BaseModel):
    id: UUID
    username: str
    display_name: str
    bio: str
    character: dict[str, Any]
    xp: int
    streak: int
    created_at: datetime

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class TokenPair(BaseModel):
    user: UserOut
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    is_new_user: bool = False

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class QuestionOut(BaseModel):
    id: UUID
    type: str
    question: str
    options: list[Any] | None = None
    pairs: list[Any] | None = None
    items: list[Any] | None = None
    points: int

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class LessonOut(BaseModel):
    id: UUID
    unit_id: UUID
    title: str
    difficulty: str
    content: list[dict[str, Any]]
    xp_reward: int
    questions: list[QuestionOut]

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class AnswerSubmission(BaseModel):
    answers: dict[UUID, Any]
    time_taken_seconds: int = Field(default=0, ge=0, le=86400)

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class AssessmentResult(BaseModel):
    attempt_id: UUID
    assessment_id: UUID
    score: int
    correct_answers: int
    incorrect_answers: int
    total_questions: int
    accuracy: int
    xp_earned: int
    time_taken_seconds: int
    passed: bool
    pass_threshold: int
    areas_for_improvement: list[str]

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class TopicOut(ORMModel):
    id: UUID
    slug: str
    title: str
    description: str
    icon: str
    color: str
    order: int


class UnitOut(ORMModel):
    id: UUID
    topic_id: UUID
    slug: str
    title: str
    description: str
    order: int


class AssessmentOut(BaseModel):
    id: UUID
    unit_id: UUID
    title: str
    question_count: int
    pass_threshold: int
    time_limit_minutes: int | None
    questions: list[QuestionOut]

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class TutorMessageIn(BaseModel):
    message: str = Field(min_length=1, max_length=4000)


class TutorMessageOut(BaseModel):
    id: UUID
    role: str
    content: str
    timestamp: datetime
