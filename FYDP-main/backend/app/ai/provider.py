"""Small provider protocol and explicit unconfigured implementation for development."""

from typing import Protocol


class LLMProvider(Protocol):
    def complete(self, prompt: str) -> str: ...


class DisabledProvider:
    """Makes missing AI configuration visible instead of returning fabricated model output."""

    def complete(self, prompt: str) -> str:
        raise RuntimeError("No LLM provider is configured")
