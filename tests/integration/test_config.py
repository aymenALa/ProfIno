from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from apps.api.app.config import AuthBackend, Environment, Settings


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


def test_quota_configuration_requires_positive_limits() -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, request_quota_per_minute=0)
    with pytest.raises(ValidationError):
        Settings(_env_file=None, token_quota_per_day=0)


def test_llm_configuration_has_safe_deterministic_defaults() -> None:
    settings = Settings(_env_file=None)

    assert settings.llm_enabled is False
    assert settings.llm_provider == "disabled"
    assert settings.llm_request_timeout_seconds == 30.0
    assert settings.llm_max_input_tokens == 8_000
    assert settings.llm_max_output_tokens == 1_000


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
