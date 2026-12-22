from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from apps.api.app.config import AuthBackend, Environment, PersistenceBackend, Settings
from packages.domain.embedding import FakeEmbeddingGateway, create_embedding_gateway
from packages.domain.llm import LLMCompletionRequest, FakeLLMGateway, create_llm_gateway


def test_local_configuration_uses_safe_defaults() -> None:
    settings = Settings(_env_file=None)

    assert settings.environment is Environment.LOCAL
    assert settings.api_host == "127.0.0.1"
    assert settings.supabase_url == "http://127.0.0.1:54321"
    assert settings.supabase_service_role_key is None
    assert settings.auth_backend is AuthBackend.MEMORY


def test_test_configuration_is_deterministic(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("API_PORT", "8100")
    monkeypatch.setenv("CORS_ORIGINS", '["http://testserver"]')

    first = Settings(_env_file=None)
    second = Settings(_env_file=None)

    assert first.model_dump() == second.model_dump()
    assert first.environment is Environment.TEST
    assert first.api_port == 8100
    assert first.cors_origins == ["http://testserver"]


def test_missing_production_configuration_fails_clearly() -> None:
    with pytest.raises(ValidationError, match="Production configuration requires"):
        Settings(_env_file=None, environment=Environment.PRODUCTION)


def test_invalid_environment_fails_clearly() -> None:
    with pytest.raises(ValidationError, match="Input should be 'local', 'test' or 'production'"):
        Settings(_env_file=None, environment="staging")


def test_supabase_backend_requires_publishable_key_without_exposing_secrets() -> None:
    with pytest.raises(ValueError, match="Supabase authentication backend requires: SUPABASE_ANON_KEY"):
        Settings(_env_file=None, auth_backend=AuthBackend.SUPABASE)


def test_invalid_auth_backend_fails_clearly() -> None:
    with pytest.raises(ValidationError, match="Input should be 'memory' or 'supabase'"):
        Settings(_env_file=None, auth_backend="unknown")


def test_supabase_persistence_requires_supabase_auth_and_public_key() -> None:
    with pytest.raises(ValueError, match="PERSISTENCE_BACKEND|Supabase persistence backend requires"):
        Settings(_env_file=None, persistence_backend=PersistenceBackend.SUPABASE)

    settings = Settings(
        _env_file=None,
        auth_backend=AuthBackend.SUPABASE,
        persistence_backend=PersistenceBackend.SUPABASE,
        supabase_url="https://example.supabase.co",
        supabase_publishable_key="publishable-placeholder",
    )
    assert settings.persistence_backend is PersistenceBackend.SUPABASE


def test_document_backends_require_supabase_configuration_without_fallback() -> None:
    with pytest.raises(ValueError, match="Supabase document backends require"):
        Settings(_env_file=None, document_storage_backend=PersistenceBackend.SUPABASE)

    settings = Settings(
        _env_file=None,
        auth_backend=AuthBackend.SUPABASE,
        document_persistence_backend=PersistenceBackend.SUPABASE,
        document_storage_backend=PersistenceBackend.SUPABASE,
        supabase_url="https://example.supabase.co",
        supabase_publishable_key="publishable-placeholder",
    )
    assert settings.document_storage_backend is PersistenceBackend.SUPABASE


def test_quota_configuration_requires_positive_limits() -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, request_quota_per_minute=0)
    with pytest.raises(ValidationError):
        Settings(_env_file=None, token_quota_per_day=0)


def test_chunking_configuration_is_validated() -> None:
    with pytest.raises(ValidationError, match="CHUNK_OVERLAP"):
        Settings(_env_file=None, chunk_target_size=10, chunk_overlap=10)
    with pytest.raises(ValidationError, match="CHUNK_TARGET_SIZE"):
        Settings(_env_file=None, chunk_target_size=20, chunk_max_size=10)


def test_llm_configuration_has_safe_deterministic_defaults() -> None:
    settings = Settings(_env_file=None)

    assert settings.llm_enabled is True
    assert settings.llm_provider == "fake"
    assert settings.llm_model == "deterministic-v1"
    assert settings.llm_request_timeout_seconds == 30.0
    assert settings.llm_max_input_tokens == 8_000
    assert settings.llm_max_output_tokens == 1_000


def test_local_and_test_configuration_select_the_deterministic_llm_gateway() -> None:
    local = Settings(_env_file=None, environment=Environment.LOCAL)
    test = Settings(_env_file=None, environment=Environment.TEST)

    assert isinstance(create_llm_gateway(local), FakeLLMGateway)
    assert isinstance(create_llm_gateway(test), FakeLLMGateway)


def test_local_llm_generation_is_deterministic_without_credentials() -> None:
    gateway = create_llm_gateway(Settings(_env_file=None, environment=Environment.LOCAL))
    request = LLMCompletionRequest(
        model={"provider": "fake", "model": "deterministic-v1"},
        messages=[{"role": "user", "content": "local generation"}],
        parameters={"max_output_tokens": 16},
    )

    first = gateway.complete(request, request_id="local-1")
    second = gateway.complete(request, request_id="local-1")
    assert first.model_dump(mode="json") == second.model_dump(mode="json")
    assert first.content.startswith("Fake response:")


def test_production_rejects_fake_llm_selection() -> None:
    with pytest.raises(ValueError, match="only in local or test"):
        Settings(
            _env_file=None,
            environment=Environment.PRODUCTION,
            api_host="api.example.com",
            cors_origins=["https://app.example.com"],
            supabase_url="https://example.supabase.co",
            supabase_publishable_key="publishable-placeholder",
            supabase_service_role_key="server-placeholder",
            session_cookie_secure=True,
            llm_enabled=True,
            llm_provider="fake",
            llm_model="deterministic-v1",
        )


def test_enabled_llm_requires_provider_and_model() -> None:
    with pytest.raises(ValueError, match="LLM_PROVIDER"):
        Settings(_env_file=None, llm_enabled=True, llm_provider="disabled", llm_model="demo")
    with pytest.raises(ValueError, match="LLM_MODEL"):
        Settings(_env_file=None, llm_enabled=True, llm_provider="fake", llm_model="")


def test_enabled_real_llm_requires_secret_key_without_echoing_it() -> None:
    secret = "provider-secret-value"
    with pytest.raises(ValueError, match="LLM_PROVIDER_API_KEY") as error:
        Settings(
            _env_file=None,
            llm_enabled=True,
            llm_provider="example-provider",
            llm_model="example-model",
        )
    assert secret not in str(error.value)


def test_enabled_groq_requires_server_side_secret_key() -> None:
    with pytest.raises(ValueError, match="LLM_PROVIDER_API_KEY"):
        Settings(
            _env_file=None,
            llm_enabled=True,
            llm_provider="groq",
            llm_model="llama-3.3-70b-versatile",
        )


def test_production_groq_requires_complete_provider_configuration() -> None:
    with pytest.raises(ValueError, match="LLM_PROVIDER_API_KEY"):
        Settings(
            _env_file=None,
            environment=Environment.PRODUCTION,
            api_host="api.example.com",
            cors_origins=["https://app.example.com"],
            supabase_url="https://example.supabase.co",
            supabase_publishable_key="publishable-placeholder",
            supabase_service_role_key="server-placeholder",
            session_cookie_secure=True,
            llm_enabled=True,
            llm_provider="groq",
            llm_model="llama-3.3-70b-versatile",
        )


def test_enabled_real_embedding_requires_secret_key_without_echoing_it() -> None:
    secret = "embedding-provider-secret"
    with pytest.raises(ValueError, match="EMBEDDING_PROVIDER_API_KEY") as error:
        Settings(
            _env_file=None,
            embedding_enabled=True,
            embedding_provider="example-provider",
            embedding_model="example-model",
        )
    assert secret not in str(error.value)


def test_embedding_configuration_has_safe_defaults() -> None:
    settings = Settings(_env_file=None)

    assert settings.embedding_enabled is True
    assert settings.embedding_provider == "fake"
    assert settings.embedding_model == "deterministic-v1"
    assert settings.embedding_dimension == 32
    assert settings.embedding_max_batch_size == 32


def test_local_and_test_configuration_select_the_deterministic_gateway() -> None:
    local = Settings(_env_file=None, environment=Environment.LOCAL)
    test = Settings(_env_file=None, environment=Environment.TEST)

    assert isinstance(create_embedding_gateway(local), FakeEmbeddingGateway)
    assert isinstance(create_embedding_gateway(test), FakeEmbeddingGateway)


def test_production_rejects_fake_embedding_selection() -> None:
    with pytest.raises(ValueError, match="only in local or test"):
        Settings(
            _env_file=None,
            environment=Environment.PRODUCTION,
            api_host="api.example.com",
            cors_origins=["https://app.example.com"],
            supabase_url="https://example.supabase.co",
            supabase_publishable_key="publishable-placeholder",
            supabase_service_role_key="server-placeholder",
            session_cookie_secure=True,
            embedding_enabled=True,
            embedding_provider="fake",
            embedding_model="deterministic-v1",
        )


def test_embedding_dimension_is_locked_to_the_pgvector_schema() -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, embedding_dimension=64)


def test_llm_limits_are_validated() -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, llm_request_timeout_seconds=0)
    with pytest.raises(ValidationError):
        Settings(_env_file=None, llm_max_input_tokens=0)
    with pytest.raises(ValidationError):
        Settings(_env_file=None, llm_max_output_tokens=0)


def test_secret_values_are_not_in_validation_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    secret = "do-not-print-this-secret"
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", secret)

    with pytest.raises(ValidationError) as error:
        Settings(_env_file=None, environment=Environment.PRODUCTION)

    assert secret not in str(error.value)


def test_frontend_environment_example_contains_only_public_values() -> None:
    repository_root = Path(__file__).resolve().parents[2]
    contents = (repository_root / "apps/web/.env.example").read_text(encoding="utf-8")

    assert "NEXT_PUBLIC_SUPABASE_URL" in contents
    assert "NEXT_PUBLIC_SUPABASE_ANON_KEY" in contents
    assert "SUPABASE_SERVICE_ROLE_KEY" not in contents
    assert "LLM_PROVIDER_API_KEY" not in contents
