from __future__ import annotations

from enum import StrEnum
from functools import lru_cache
from typing import Final, Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Environment(StrEnum):
    LOCAL = "local"
    TEST = "test"
    PRODUCTION = "production"


class AuthBackend(StrEnum):
    MEMORY = "memory"
    SUPABASE = "supabase"


class PersistenceBackend(StrEnum):
    MEMORY = "memory"
    SUPABASE = "supabase"


LOCAL_DEFAULT_CORS_ORIGINS: Final[tuple[str, ...]] = ("http://localhost:3000",)
LOCAL_DEFAULT_SUPABASE_URL: Final[str] = "http://127.0.0.1:54321"


class Settings(BaseSettings):
    """Validated application configuration with no external side effects."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_prefix="",
        case_sensitive=False,
        extra="ignore",
        populate_by_name=True,
    )

    app_name: str = "ProfIno"
    environment: Environment = Field(default=Environment.LOCAL, validation_alias="APP_ENV")

    api_host: str | None = None
    api_port: int = Field(default=8000, ge=1, le=65535)
    cors_origins: list[str] = Field(default_factory=lambda: list(LOCAL_DEFAULT_CORS_ORIGINS))

    supabase_url: str | None = None
    supabase_publishable_key: SecretStr | None = Field(
        default=None,
        validation_alias="SUPABASE_ANON_KEY",
    )
    supabase_service_role_key: SecretStr | None = Field(
        default=None,
        validation_alias="SUPABASE_SERVICE_ROLE_KEY",
    )
    supabase_auth_timeout_seconds: float = Field(default=10.0, gt=0)
    auth_backend: AuthBackend = Field(default=AuthBackend.MEMORY, validation_alias="AUTH_BACKEND")
    persistence_backend: PersistenceBackend = Field(
        default=PersistenceBackend.MEMORY,
        validation_alias="PERSISTENCE_BACKEND",
    )
    document_persistence_backend: PersistenceBackend = Field(
        default=PersistenceBackend.MEMORY,
        validation_alias="DOCUMENT_PERSISTENCE_BACKEND",
    )
    document_storage_backend: PersistenceBackend = Field(
        default=PersistenceBackend.MEMORY,
        validation_alias="DOCUMENT_STORAGE_BACKEND",
    )
    document_max_size_bytes: int = Field(default=100 * 1024 * 1024, ge=1, le=100 * 1024 * 1024)
    document_max_extracted_text_chars: int = Field(default=5_000_000, ge=1, le=20_000_000)
    document_allowed_mime_types: list[str] = Field(
        default_factory=lambda: [
            "application/pdf",
            "text/plain",
            "text/markdown",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        ]
    )
    document_allowed_extensions: list[str] = Field(
        default_factory=lambda: [".pdf", ".txt", ".md", ".markdown", ".docx"]
    )

    chunk_target_size: int = Field(default=1_200, gt=0)
    chunk_overlap: int = Field(default=200, ge=0)
    chunk_max_chunks: int = Field(default=10_000, gt=0)
    chunk_max_size: int = Field(default=4_000, gt=0)
    chunk_min_size: int = Field(default=1, gt=0)

    storage_bucket: str = "profino-local"
    storage_max_file_size_bytes: int = Field(default=100 * 1024 * 1024, ge=1, le=100 * 1024 * 1024)

    runtime_provider: Literal["native", "anythingllm"] = Field(
        default="native",
        validation_alias="RAG_RUNTIME",
    )
    rag_mode: Literal["native", "educational_tree"] = Field(
        default="native",
        validation_alias="RAG_MODE",
    )
    educational_tree_enabled: bool = Field(
        default=False,
        validation_alias="EDUCATIONAL_TREE_ENABLED",
    )
    anythingllm_endpoint: str | None = Field(default=None, validation_alias="ANYTHINGLLM_ENDPOINT")
    anythingllm_workspace_slug: str | None = Field(default=None, validation_alias="ANYTHINGLLM_WORKSPACE_SLUG")
    anythingllm_api_key: SecretStr | None = Field(default=None, validation_alias="ANYTHINGLLM_API_KEY")
    anythingllm_timeout_seconds: float = Field(default=30.0, gt=0, le=120)
    llm_provider: str = "disabled"
    llm_model: str = "not-configured"
    llm_enabled: bool = False
    llm_provider_base_url: str = Field(
        default="https://api.groq.com/openai/v1",
        validation_alias="LLM_PROVIDER_BASE_URL",
    )
    llm_request_timeout_seconds: float = Field(default=30.0, gt=0, le=300)
    llm_max_input_tokens: int = Field(default=8_000, gt=0, le=128_000)
    llm_max_output_tokens: int = Field(default=1_000, gt=0, le=32_000)
    llm_provider_api_key: SecretStr | None = Field(
        default=None,
        validation_alias="LLM_PROVIDER_API_KEY",
    )
    luna_endpoint: str = Field(
        default="https://api.experientiallabs.ai/v1",
        validation_alias="LUNA_ENDPOINT",
    )
    luna_api_key: SecretStr | None = Field(
        default=None,
        validation_alias="LUNA_API_KEY",
    )

    youtube_connector_enabled: bool = Field(default=False, validation_alias="YOUTUBE_CONNECTOR_ENABLED")
    youtube_data_api_key: SecretStr | None = Field(default=None, validation_alias="YOUTUBE_DATA_API_KEY")
    youtube_api_timeout_seconds: float = Field(default=10.0, gt=0, le=60)
    youtube_api_max_results: int = Field(default=5, ge=1, le=20)
    youtube_api_max_response_bytes: int = Field(default=512_000, ge=1_024, le=2_000_000)

    embedding_provider: str = "disabled"
    embedding_model: str = "not-configured"
    embedding_enabled: bool = False
    # Locked to the pgvector dimension in the document_chunks migration.
    embedding_dimension: Literal[32] = 32
    embedding_max_input_chars: int = Field(default=100_000, gt=0)
    embedding_max_batch_size: int = Field(default=32, gt=0)
    embedding_request_timeout_seconds: float = Field(default=30.0, gt=0, le=300)
    embedding_provider_api_key: SecretStr | None = Field(
        default=None,
        validation_alias="EMBEDDING_PROVIDER_API_KEY",
    )

    anonymous_session_ttl_seconds: int = Field(default=86_400, ge=60)
    anonymous_max_sessions_per_ip: int = Field(default=10, ge=1)
    request_quota_per_minute: int = Field(default=30, ge=1)
    token_quota_per_day: int = Field(default=100_000, ge=1)

    session_cookie_name: str = "profino_session"
    session_cookie_same_site: Literal["lax", "strict", "none"] = "lax"
    session_cookie_secure: bool | None = None
    supabase_access_cookie_name: str = "profino_access_token"
    supabase_refresh_cookie_name: str = "profino_refresh_token"

    logging_level: str = "INFO"

    @model_validator(mode="after")
    def validate_environment_requirements(self) -> Settings:
        self._validate_chunking_requirements()
        if self.environment is not Environment.PRODUCTION:
            # Local and test runs are intentionally self-contained. The disabled
            # defaults are upgraded to deterministic gateways; an explicitly
            # configured provider is still validated by its provider requirements.
            if not self.embedding_enabled and self.embedding_provider == "disabled":
                self.embedding_enabled = True
                self.embedding_provider = "fake"
                self.embedding_model = "deterministic-v1"
            if not self.llm_enabled and self.llm_provider == "disabled":
                self.llm_enabled = True
                self.llm_provider = "fake"
                self.llm_model = "deterministic-v1"
            if self.api_host is None:
                self.api_host = "127.0.0.1"
            if self.supabase_url is None:
                self.supabase_url = LOCAL_DEFAULT_SUPABASE_URL
            if self.session_cookie_secure is None:
                self.session_cookie_secure = False
            self._validate_auth_backend_requirements()
            self._validate_persistence_backend_requirements()
            self._validate_document_backend_requirements()
            return self

        missing: list[str] = []
        for field_name, value in (
            ("API_HOST", self.api_host),
            ("CORS_ORIGINS", self.cors_origins),
            ("SUPABASE_URL", self.supabase_url),
            ("SUPABASE_ANON_KEY", self.supabase_publishable_key),
            ("SUPABASE_SERVICE_ROLE_KEY", self.supabase_service_role_key),
        ):
            if value is None or value == []:
                missing.append(field_name)

        if self.api_host in {"localhost", "127.0.0.1", "::1"}:
            missing.append("API_HOST (must not be localhost in production)")
        if any(origin.startswith(("http://localhost", "http://127.0.0.1")) for origin in self.cors_origins):
            missing.append("CORS_ORIGINS (must not contain localhost in production)")
        if self.llm_enabled and self.llm_provider != "fake":
            if self.llm_provider == "luna" and self.luna_api_key is None:
                missing.append("LUNA_API_KEY when LLM_PROVIDER=luna")
            elif self.llm_provider != "luna" and self.llm_provider_api_key is None:
                missing.append("LLM_PROVIDER_API_KEY when LLM_ENABLED=true")
        if self.session_cookie_secure is False:
            missing.append("SESSION_COOKIE_SECURE=true in production")
        self.session_cookie_secure = True

        if missing:
            raise ValueError("Production configuration requires valid values for: " + ", ".join(missing))

        self._validate_auth_backend_requirements()
        self._validate_persistence_backend_requirements()
        self._validate_document_backend_requirements()
        return self

    def _validate_chunking_requirements(self) -> None:
        if self.chunk_overlap >= self.chunk_target_size:
            raise ValueError("CHUNK_OVERLAP must be smaller than CHUNK_TARGET_SIZE")
        if self.chunk_target_size > self.chunk_max_size:
            raise ValueError("CHUNK_TARGET_SIZE must not exceed CHUNK_MAX_SIZE")
        if self.chunk_min_size > self.chunk_target_size:
            raise ValueError("CHUNK_MIN_SIZE must not exceed CHUNK_TARGET_SIZE")

    def _validate_auth_backend_requirements(self) -> None:
        if self.auth_backend is AuthBackend.SUPABASE:
            missing: list[str] = []
            if not self.supabase_url:
                missing.append("SUPABASE_URL")
            if self.supabase_publishable_key is None:
                missing.append("SUPABASE_ANON_KEY")
            if missing:
                raise ValueError(
                    "Supabase authentication backend requires: " + ", ".join(missing)
                )

    def _validate_persistence_backend_requirements(self) -> None:
        if self.persistence_backend is PersistenceBackend.SUPABASE:
            missing: list[str] = []
            if not self.supabase_url:
                missing.append("SUPABASE_URL")
            if self.supabase_publishable_key is None:
                missing.append("SUPABASE_ANON_KEY")
            if self.auth_backend is not AuthBackend.SUPABASE:
                missing.append("AUTH_BACKEND=supabase")
            if missing:
                raise ValueError(
                    "Supabase persistence backend requires: " + ", ".join(missing)
                )

    def _validate_document_backend_requirements(self) -> None:
        if self.document_persistence_backend is PersistenceBackend.SUPABASE or self.document_storage_backend is PersistenceBackend.SUPABASE:
            missing: list[str] = []
            if not self.supabase_url:
                missing.append("SUPABASE_URL")
            if self.supabase_publishable_key is None:
                missing.append("SUPABASE_ANON_KEY")
            if self.auth_backend is not AuthBackend.SUPABASE:
                missing.append("AUTH_BACKEND=supabase")
            if missing:
                raise ValueError(
                    "Supabase document backends require: " + ", ".join(missing)
                )

    @model_validator(mode="after")
    def validate_llm_requirements(self) -> Settings:
        if self.environment is Environment.PRODUCTION and self.llm_provider == "fake":
            raise ValueError("LLM_PROVIDER=fake is allowed only in local or test environments")
        if self.llm_enabled:
            if not self.llm_provider or self.llm_provider == "disabled":
                raise ValueError("LLM_PROVIDER must be configured when LLM_ENABLED=true")
            if not self.llm_model or self.llm_model == "not-configured":
                raise ValueError("LLM_MODEL must be configured when LLM_ENABLED=true")
            if self.llm_provider == "luna" and self.luna_api_key is None:
                raise ValueError("LUNA_API_KEY is required when LLM_PROVIDER=luna")
            if self.llm_provider != "fake" and self.llm_provider != "luna" and self.llm_provider_api_key is None:
                raise ValueError("LLM_PROVIDER_API_KEY is required when a real LLM provider is enabled")
        return self

    @model_validator(mode="after")
    def validate_embedding_requirements(self) -> Settings:
        if self.environment is Environment.PRODUCTION and self.embedding_provider == "fake":
            raise ValueError("EMBEDDING_PROVIDER=fake is allowed only in local or test environments")
        if self.embedding_enabled:
            if not self.embedding_provider or self.embedding_provider == "disabled":
                raise ValueError("EMBEDDING_PROVIDER must be configured when EMBEDDING_ENABLED=true")
            if not self.embedding_model:
                raise ValueError("EMBEDDING_MODEL must be configured when EMBEDDING_ENABLED=true")
            if self.embedding_provider != "fake" and self.embedding_provider_api_key is None:
                raise ValueError(
                    "EMBEDDING_PROVIDER_API_KEY is required when a real embedding provider is enabled"
                )
        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return process configuration once; tests can call ``cache_clear``."""

    return Settings()
