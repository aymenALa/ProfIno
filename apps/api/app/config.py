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

    storage_bucket: str = "profino-local"
    storage_max_file_size_bytes: int = Field(default=50 * 1024 * 1024, ge=1)

    llm_provider: str = "disabled"
    llm_model: str = "not-configured"
    llm_enabled: bool = False
    llm_request_timeout_seconds: float = Field(default=30.0, gt=0, le=300)
    llm_max_input_tokens: int = Field(default=8_000, gt=0, le=128_000)
    llm_max_output_tokens: int = Field(default=1_000, gt=0, le=32_000)
    llm_provider_api_key: SecretStr | None = Field(
        default=None,
        validation_alias="LLM_PROVIDER_API_KEY",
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
        if self.environment is not Environment.PRODUCTION:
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
        if self.llm_enabled and self.llm_provider_api_key is None:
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
        if self.llm_enabled:
            if not self.llm_provider or self.llm_provider == "disabled":
                raise ValueError("LLM_PROVIDER must be configured when LLM_ENABLED=true")
            if not self.llm_model:
                raise ValueError("LLM_MODEL must be configured when LLM_ENABLED=true")
            if self.llm_provider != "fake" and self.llm_provider_api_key is None:
                raise ValueError("LLM_PROVIDER_API_KEY is required when a real LLM provider is enabled")
        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return process configuration once; tests can call ``cache_clear``."""

    return Settings()
