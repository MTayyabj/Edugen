"""Strict response shapes for math lessons and graph extraction."""

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


def to_camel(value: str) -> str:
    return re.sub(r"_([a-z])", lambda match: match.group(1).upper(), value)


class StructuredModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, extra="forbid")


class LessonSection(StructuredModel):
    heading: str = Field(min_length=1, max_length=160)
    explanation: str = Field(min_length=1)
    mathematical_notation: list[str] = Field(default_factory=list)


class WorkedExampleStep(StructuredModel):
    step_number: int = Field(ge=1)
    explanation: str = Field(min_length=1)
    equation: str = ""
    result: str = ""


class WorkedExample(StructuredModel):
    title: str = Field(min_length=1, max_length=160)
    problem: str = Field(min_length=1)
    application_field: str = ""
    steps: list[WorkedExampleStep] = Field(min_length=1)
    final_answer: str = Field(min_length=1)


class RelatedConcept(StructuredModel):
    concept: str = Field(min_length=1)
    relationship: str = Field(min_length=1)
    explanation: str = Field(min_length=1)


class GeneratedLesson(StructuredModel):
    topic: str = Field(min_length=1, max_length=240)
    difficulty: Literal["easy", "medium", "hard"]
    learning_objectives: list[str] = Field(min_length=1)
    prerequisites: list[str] = Field(default_factory=list)
    introduction: str = Field(min_length=1)
    sections: list[LessonSection] = Field(min_length=1)
    worked_examples: list[WorkedExample] = Field(min_length=1)
    applications: list[str] = Field(default_factory=list)
    related_concepts: list[RelatedConcept] = Field(default_factory=list)
    key_takeaways: list[str] = Field(min_length=1)

    @model_validator(mode="after")
    def ensure_examples_are_complete(self):
        for example in self.worked_examples:
            step_numbers = [step.step_number for step in example.steps]
            if step_numbers != list(range(1, len(step_numbers) + 1)):
                raise ValueError("worked example step numbers must be sequential starting at 1")
        return self


class ExtractedTriple(StructuredModel):
    entity1: str = Field(min_length=1, max_length=240)
    relationship: str = Field(min_length=1, max_length=120)
    entity2: str = Field(min_length=1, max_length=240)
    entity1_type: str = Field(default="mathematical_concept", max_length=80)
    entity2_type: str = Field(default="mathematical_concept", max_length=80)
    context: str = Field(default="", max_length=3000)


class TripleExtractionResponse(StructuredModel):
    triples: list[ExtractedTriple] = Field(default_factory=list, max_length=100)
