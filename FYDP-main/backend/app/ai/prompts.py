"""Versioned prompt construction kept separate from request handlers."""

import json

from app.ai.content_schemas import GeneratedLesson, TripleExtractionResponse


PROMPT_VERSION = "math-kg-rag-v1"

SYSTEM_INSTRUCTIONS = """You are an expert mathematics instructor and learning-content generator.
Generate accurate, understandable, pedagogically structured mathematics learning material.
Ground course-specific explanations in the supplied course material and validated knowledge graph.
Preserve the direction and meaning of graph relationships. Do not invent course-specific facts,
mathematical relationships, or citations. Never present model-created source references as real.
When retrieved course evidence is insufficient, clearly distinguish general mathematical knowledge
from information grounded in the retrieved material. Keep the lesson focused on the selected topic."""


def build_lesson_prompt(preferences: dict, context: dict, *, example_count: int = 2) -> str:
    schema = json.dumps(GeneratedLesson.model_json_schema(by_alias=True), ensure_ascii=False)
    return f"""SYSTEM INSTRUCTIONS
{SYSTEM_INSTRUCTIONS}

VALIDATED LEARNER PREFERENCES
{json.dumps(preferences, ensure_ascii=False, indent=2)}

PERSONALIZATION RULES
- Topic determines the main concept; do not drift to unrelated topics.
- Adjust vocabulary and sentence complexity to English proficiency without changing mathematical meaning.
- Use the chosen application field for relevant examples where it naturally fits; do not force an irrelevant application.
- Easy: introduce foundations and simple worked examples. Medium: balanced reasoning and practical examples.
- Hard: deeper reasoning, more complex examples, and appropriate notation.

RETRIEVED COURSE MATERIAL AND SOURCE REFERENCES
{json.dumps(context.get('chunks', []), ensure_ascii=False, indent=2)}

VALIDATED KNOWLEDGE-GRAPH NODES
{json.dumps(context.get('nodes', []), ensure_ascii=False, indent=2)}

VALIDATED KNOWLEDGE-GRAPH RELATIONSHIPS
{json.dumps(context.get('relationships', []), ensure_ascii=False, indent=2)}

OUTPUT REQUIREMENTS
Return one JSON object matching this schema. Include a topic introduction, learning objectives, prerequisites,
conceptual explanation with mathematical notation, exactly {example_count} worked examples when possible,
step-by-step solutions, relevant field applications, connected concepts, and key takeaways. Keep the examples
mathematically correct. If a section is not supported by course context, use general mathematics and do not
claim that it came from the course. Backend source references are attached separately.

JSON SCHEMA
{schema}"""


def build_triple_extraction_prompt(chunk: str) -> str:
    schema = json.dumps(TripleExtractionResponse.model_json_schema(by_alias=True), ensure_ascii=False)
    return f"""Extract only mathematical entities and relationships explicitly supported by this source text.
Use meaningful relationship direction and preserve relationship labels. Do not infer unsupported edges.
For each triple, include entity types and a short supporting context. Return an empty triples array if no
reliable relationship is stated. Use the standardized [Entity1, Relationship, Entity2] representation.

SOURCE TEXT
{chunk}

Return JSON matching this schema:
{schema}"""
