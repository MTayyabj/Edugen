"""Environment-driven settings; secrets and database credentials never live in code."""

from functools import lru_cache

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "Edu Gen API"
    environment: str = "development"
    database_url: str = "postgresql+psycopg://localhost:5432/edugen"
    jwt_secret_key: SecretStr = SecretStr("development-only-change-me")
    jwt_access_token_minutes: int = 30
    jwt_refresh_token_days: int = 14
    google_client_ids: str = ""
    cors_origins: list[str] = ["http://localhost:8081", "http://127.0.0.1:8081", "http://localhost:19006"]
    llm_provider: str = "disabled"
    llm_api_key: SecretStr | None = None
    llm_base_url: str = "http://localhost:8001/v1"
    llm_model_name: str = ""
    llm_timeout: float = Field(default=120.0, gt=0, le=900)
    llm_max_retries: int = Field(default=2, ge=0, le=5)
    llm_max_tokens: int = Field(default=6000, ge=128, le=32000)
    llm_temperature: float = 0.3
    embedding_provider: str = "local"
    embedding_base_url: str = "http://localhost:8002/v1"
    embedding_api_key: SecretStr | None = None
    embedding_model_name: str = "BAAI/bge-base-en-v1.5"
    embedding_timeout: float = Field(default=30.0, gt=0, le=300)
    embedding_dimensions: int = 768
    embedding_device: str = "auto"
    embedding_cache_dir: str | None = None
    embedding_local_files_only: bool = False
    embedding_batch_size: int = Field(default=32, ge=1, le=512)
    kg_admin_user_ids: str = ""
    initial_top_k: int = Field(default=5, ge=1, le=100)
    max_traversal_depth: int = Field(default=2, ge=0, le=10)
    max_expanded_nodes: int = Field(default=40, ge=1, le=500)
    max_context_characters: int = Field(default=18000, ge=1000, le=100000)
    document_chunk_tokens: int = Field(default=1000, ge=100, le=10000)
    document_chunk_overlap: int = Field(default=100, ge=0, le=9999)
    generation_examples: int = Field(default=2, ge=1, le=10)
    generation_worker_enabled: bool = False
    generation_worker_poll_seconds: float = Field(default=2.0, ge=0.25, le=60)

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    @field_validator("cors_origins", mode="before")
    @classmethod
    def parse_origins(cls, value: object) -> object:
        return value.split(",") if isinstance(value, str) and not value.lstrip().startswith("[") else value

    @property
    def configured_google_client_ids(self) -> list[str]:
        return [client_id.strip() for client_id in self.google_client_ids.split(",") if client_id.strip()]

    @property
    def configured_kg_admin_user_ids(self) -> set[str]:
        return {user_id.strip() for user_id in self.kg_admin_user_ids.split(",") if user_id.strip()}

    @field_validator("embedding_dimensions")
    @classmethod
    def validate_embedding_dimensions(cls, value: int) -> int:
        if not 1 <= value <= 2000:
            raise ValueError("EMBEDDING_DIMENSIONS must be between 1 and pgvector's 2,000-dimension vector limit")
        return value

    @model_validator(mode="after")
    def validate_chunk_overlap(self):
        if self.document_chunk_overlap >= self.document_chunk_tokens:
            raise ValueError("DOCUMENT_CHUNK_OVERLAP must be smaller than DOCUMENT_CHUNK_TOKENS")
        return self

    @model_validator(mode="after")
    def require_secured_remote_inference_in_production(self):
        if self.environment != "production":
            return self
        if self.llm_provider != "openai_compatible" or self.embedding_provider not in {"local", "openai_compatible"}:
            raise ValueError("Production requires a configured self-hosted LLM and local or self-hosted embedding provider")
        if not self.generation_worker_enabled:
            raise ValueError("GENERATION_WORKER_ENABLED must be true in production")
        if not self.llm_model_name.strip() or not self.embedding_model_name.strip():
            raise ValueError("Production requires explicit generation and embedding model names")
        providers = [(self.llm_provider, self.llm_base_url, self.llm_api_key, "LLM")]
        if self.embedding_provider == "openai_compatible":
            providers.append((self.embedding_provider, self.embedding_base_url, self.embedding_api_key, "embedding"))
        for provider, base_url, api_key, label in providers:
            if provider == "openai_compatible":
                if not api_key or not api_key.get_secret_value().strip():
                    raise ValueError(f"{label} API key is required in production")
                if not base_url.startswith("https://"):
                    raise ValueError(f"{label} inference endpoint must use HTTPS in production")
        return self

    @field_validator("jwt_secret_key")
    @classmethod
    def require_secure_secret_in_production(cls, value: SecretStr, info):
        if info.data.get("environment") == "production" and len(value.get_secret_value()) < 32:
            raise ValueError("JWT_SECRET_KEY must be at least 32 characters in production")
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
