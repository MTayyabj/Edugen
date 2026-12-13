"""Configurable LLM and embedding adapters for mock or self-hosted inference."""

from __future__ import annotations

import hashlib
import json
import math
import re
import time
from functools import lru_cache
from typing import Any, Protocol, Type

import httpx
from pydantic import BaseModel, ValidationError

from app.core.config import Settings, settings


class ProviderError(RuntimeError):
    def __init__(self, message: str, code: str = "inference_error"):
        super().__init__(message)
        self.code = code


class ProviderTimeout(ProviderError):
    def __init__(self):
        super().__init__("The inference service timed out", "inference_timeout")


class ProviderUnavailable(ProviderError):
    def __init__(self):
        super().__init__("The inference service is unavailable or not configured", "inference_unavailable")


class LLMProvider(Protocol):
    def generate(self, prompt: str, **kwargs: Any) -> str: ...

    def generate_structured(self, prompt: str, schema: Type[BaseModel], **kwargs: Any) -> BaseModel: ...

    def health_check(self) -> bool: ...


class EmbeddingProvider(Protocol):
    model_name: str

    dimensions: int

    def embed(self, texts: list[str]) -> list[list[float]]: ...

    def health_check(self) -> bool: ...


class DisabledLLMProvider:
    def generate(self, prompt: str, **kwargs: Any) -> str:
        raise ProviderUnavailable()

    def generate_structured(self, prompt: str, schema: Type[BaseModel], **kwargs: Any) -> BaseModel:
        raise ProviderUnavailable()

    def health_check(self) -> bool:
        return False


class MockLLMProvider:
    """Explicit test/development stub; its output is never presented as real model inference."""

    def generate(self, prompt: str, **kwargs: Any) -> str:
        return "{}"

    def generate_structured(self, prompt: str, schema: Type[BaseModel], **kwargs: Any) -> BaseModel:
        mock_value = kwargs.get("mock_value")
        if mock_value is None:
            raise ProviderError("Mock provider requires explicit fixture output", "mock_output_missing")
        return schema.model_validate(mock_value)

    def health_check(self) -> bool:
        return True


class OpenAICompatibleLLMProvider:
    def __init__(self, configuration: Settings = settings):
        self.settings = configuration

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.settings.llm_api_key and self.settings.llm_api_key.get_secret_value().strip():
            headers["Authorization"] = f"Bearer {self.settings.llm_api_key.get_secret_value()}"
        return headers

    def _request(self, body: dict[str, Any]) -> str:
        url = f"{self.settings.llm_base_url.rstrip('/')}/chat/completions"
        retries = max(0, self.settings.llm_max_retries)
        for attempt in range(retries + 1):
            try:
                response = httpx.post(url, headers=self._headers(), json=body, timeout=self.settings.llm_timeout)
                if response.status_code in {408, 429} or response.status_code >= 500:
                    if attempt < retries:
                        time.sleep(min(0.25 * (2**attempt), 2.0))
                        continue
                response.raise_for_status()
                parsed = response.json()
                choice = parsed["choices"][0]
                if choice.get("finish_reason") == "length":
                    raise ProviderError(
                        "The model hit its completion token limit; increase LLM_MAX_TOKENS or shorten the requested output",
                        "incomplete_model_response",
                    )
                content = choice["message"]["content"]
                if not isinstance(content, str) or not content.strip():
                    raise ProviderError("Inference service returned an empty response", "invalid_model_response")
                return content
            except httpx.TimeoutException as exc:
                if attempt < retries:
                    time.sleep(min(0.25 * (2**attempt), 2.0))
                    continue
                raise ProviderTimeout() from exc
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code == 402:
                    raise ProviderError(
                        "The hosted inference provider requires an available credit balance or quota",
                        "inference_payment_required",
                    ) from exc
                if exc.response.status_code in {401, 403}:
                    raise ProviderError(
                        "The hosted inference provider rejected the configured API key",
                        "inference_auth_error",
                    ) from exc
                if attempt < retries and exc.response.status_code >= 500:
                    time.sleep(min(0.25 * (2**attempt), 2.0))
                    continue
                raise ProviderError("Inference service returned an invalid or unsuccessful response", "inference_error") from exc
            except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError) as exc:
                if attempt < retries:
                    time.sleep(min(0.25 * (2**attempt), 2.0))
                    continue
                raise ProviderError("Inference service returned an invalid or unsuccessful response", "inference_error") from exc
        raise ProviderError("Inference service did not return a response", "inference_error")

    def generate(self, prompt: str, **kwargs: Any) -> str:
        return self._request({
            "model": self.settings.llm_model_name,
            "messages": [{"role": "user", "content": prompt}],
            "max_tokens": kwargs.get("max_tokens", self.settings.llm_max_tokens),
            "temperature": kwargs.get("temperature", self.settings.llm_temperature),
        })

    def generate_structured(self, prompt: str, schema: Type[BaseModel], **kwargs: Any) -> BaseModel:
        last_error: Exception | None = None
        for attempt in range(max(0, self.settings.llm_max_retries) + 1):
            content = self._request({
                "model": self.settings.llm_model_name,
                "messages": [
                    {"role": "system", "content": "Return one valid JSON object matching the requested schema. Do not include markdown fences."},
                    {"role": "user", "content": prompt if attempt == 0 else f"{prompt}\n\nYour previous response did not match the schema. Return a corrected JSON object only."},
                ],
                "response_format": {"type": "json_object"},
                "max_tokens": kwargs.get("max_tokens", self.settings.llm_max_tokens),
                "temperature": kwargs.get("temperature", self.settings.llm_temperature),
            })
            try:
                return schema.model_validate(json.loads(content))
            except (json.JSONDecodeError, ValidationError) as exc:
                last_error = exc
        raise ProviderError("Inference service returned JSON that did not match the required schema", "invalid_model_response") from last_error

    def health_check(self) -> bool:
        try:
            response = httpx.get(f"{self.settings.llm_base_url.rstrip('/')}/models", headers=self._headers(), timeout=min(self.settings.llm_timeout, 5.0))
            return response.is_success
        except httpx.HTTPError:
            return False


class MockEmbeddingProvider:
    """Deterministic feature-hash embeddings for offline tests and local development."""

    def __init__(self, model_name: str = "mock-hash-v1", dimensions: int = 384):
        self.model_name = model_name
        self.dimensions = dimensions

    def embed(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for text in texts:
            vector = [0.0] * self.dimensions
            for token in re.findall(r"[\w]+|[+\-*/=<>^]", text.casefold()):
                digest = hashlib.blake2b(token.encode("utf-8"), digest_size=8).digest()
                integer = int.from_bytes(digest, "big")
                vector[integer % self.dimensions] += -1.0 if integer & (1 << 63) else 1.0
            norm = math.sqrt(sum(value * value for value in vector))
            vectors.append([value / norm for value in vector] if norm else vector)
        return vectors

    def health_check(self) -> bool:
        return True


class OpenAICompatibleEmbeddingProvider:
    def __init__(self, configuration: Settings = settings):
        self.settings = configuration
        self.model_name = configuration.embedding_model_name
        self.dimensions = configuration.embedding_dimensions

    def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        headers = {"Content-Type": "application/json"}
        if self.settings.embedding_api_key and self.settings.embedding_api_key.get_secret_value().strip():
            headers["Authorization"] = f"Bearer {self.settings.embedding_api_key.get_secret_value()}"
        try:
            response = httpx.post(
                f"{self.settings.embedding_base_url.rstrip('/')}/embeddings",
                headers=headers,
                json={"model": self.model_name, "input": texts},
                timeout=self.settings.embedding_timeout,
            )
            response.raise_for_status()
            rows = sorted(response.json()["data"], key=lambda item: item.get("index", 0))
            vectors = [[float(value) for value in row["embedding"]] for row in rows]
        except httpx.TimeoutException as exc:
            raise ProviderTimeout() from exc
        except (httpx.HTTPError, KeyError, TypeError, ValueError) as exc:
            raise ProviderError("Embedding service failed or returned invalid data", "embedding_error") from exc
        if len(vectors) != len(texts) or any(len(vector) != self.dimensions for vector in vectors):
            raise ProviderError("Embedding service returned incompatible vector dimensions", "embedding_dimension_mismatch")
        return vectors

    def health_check(self) -> bool:
        try:
            headers = {}
            if self.settings.embedding_api_key and self.settings.embedding_api_key.get_secret_value().strip():
                headers["Authorization"] = f"Bearer {self.settings.embedding_api_key.get_secret_value()}"
            response = httpx.get(f"{self.settings.embedding_base_url.rstrip('/')}/models", headers=headers, timeout=min(self.settings.embedding_timeout, 5.0))
            return response.is_success
        except httpx.HTTPError:
            return False


@lru_cache(maxsize=2)
def _load_sentence_transformer(model_name: str, device: str, cache_dir: str | None, local_files_only: bool):
    """Load a local embedding model once per process and configuration."""
    try:
        from sentence_transformers import SentenceTransformer
    except ImportError as exc:
        raise ProviderUnavailable() from exc
    return SentenceTransformer(
        model_name,
        device=None if device.casefold() == "auto" else device,
        cache_folder=cache_dir,
        local_files_only=local_files_only,
    )


class LocalSentenceTransformerEmbeddingProvider:
    """Run Sentence Transformers in the backend process, using its CPU or CUDA device."""

    def __init__(self, configuration: Settings = settings):
        self.settings = configuration
        self.model_name = configuration.embedding_model_name
        self.dimensions = configuration.embedding_dimensions

    def _model(self):
        return _load_sentence_transformer(
            self.model_name, self.settings.embedding_device,
            self.settings.embedding_cache_dir, self.settings.embedding_local_files_only,
        )

    def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        try:
            vectors = self._model().encode(
                texts, batch_size=self.settings.embedding_batch_size,
                normalize_embeddings=True, convert_to_numpy=True, show_progress_bar=False,
            ).tolist()
        except ProviderError:
            raise
        except Exception as exc:
            raise ProviderError("Local embedding model failed to encode the input", "embedding_error") from exc
        if len(vectors) != len(texts) or any(len(vector) != self.dimensions for vector in vectors):
            raise ProviderError("Local embedding model returned incompatible vector dimensions", "embedding_dimension_mismatch")
        return [[float(value) for value in vector] for vector in vectors]

    def health_check(self) -> bool:
        try:
            return len(self.embed(["embedding model health check"])[0]) == self.dimensions
        except (ProviderError, ProviderUnavailable):
            return False


def get_llm_provider(configuration: Settings = settings) -> LLMProvider:
    if configuration.llm_provider == "mock":
        return MockLLMProvider()
    if configuration.llm_provider == "openai_compatible":
        return OpenAICompatibleLLMProvider(configuration)
    return DisabledLLMProvider()


def get_embedding_provider(configuration: Settings = settings) -> EmbeddingProvider:
    if configuration.embedding_provider == "local":
        return LocalSentenceTransformerEmbeddingProvider(configuration)
    if configuration.embedding_provider == "openai_compatible":
        return OpenAICompatibleEmbeddingProvider(configuration)
    return MockEmbeddingProvider("mock-hash-v1", configuration.embedding_dimensions)
