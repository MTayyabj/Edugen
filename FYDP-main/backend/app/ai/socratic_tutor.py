"""Socratic fallback used while a real LLM provider adapter is absent."""

from app.ai.provider import DisabledProvider


def respond_to_math_question(message: str) -> str:
    """Never claims to be a model; prompts the learner for their next reasoning step."""
    try:
        DisabledProvider().complete(message)
    except RuntimeError:
        return "The AI provider is not configured yet, so I cannot generate a personalized response. As a first step, what do you notice about the quantities in your Mathematics problem?"
    raise AssertionError("The disabled provider should never return a completion")
