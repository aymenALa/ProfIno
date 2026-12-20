from __future__ import annotations

import json
import socket
from uuid import uuid4

import pytest
from pydantic import ValidationError

from packages.domain.llm import (
    FakeLLMGateway,
    InvalidLLMRequest,
    LLMCompletionRequest,
    LLMGatewayError,
    LLMMessage,
    LLMMessageRole,
    LLMModelIdentifier,
    LLMProviderRateLimited,
    LLMQuotaExceeded,
    LLMProviderTimeout,
    LLMProviderUnavailable,
    MalformedLLMResponse,
)
from packages.domain.quota import InMemoryQuotaRepository, QuotaPrincipal, QuotaService


def _request(prompt: str = "Explain scoped retrieval.", max_output_tokens: int = 12) -> LLMCompletionRequest:
    return LLMCompletionRequest(
        model=LLMModelIdentifier(provider="fake", model="deterministic-v1"),
        messages=[LLMMessage(role=LLMMessageRole.USER, content=prompt)],
        parameters={"max_output_tokens": max_output_tokens},
    )


def _quota_service(limit: int = 100) -> QuotaService:
    return QuotaService(
        InMemoryQuotaRepository(),
        request_limit_per_minute=10,
        token_limit_per_day=limit,
    )


def _principal() -> QuotaPrincipal:
    return QuotaPrincipal(
        principal_type="anonymous",
        principal_id=uuid4(),
        session_id=uuid4(),
    )


def test_request_contract_rejects_roles_limits_and_undeclared_fields() -> None:
    with pytest.raises(ValidationError):
        LLMMessage(role="developer", content="not allowed")
    with pytest.raises(ValidationError):
        LLMMessage(role="user", content="   ")
    with pytest.raises(ValidationError):
        _request(max_output_tokens=0)
    with pytest.raises(ValidationError):
        LLMCompletionRequest(**_request().model_dump(), access_token="secret")


def test_fake_gateway_is_deterministic_and_reports_usage() -> None:
    gateway = FakeLLMGateway()
    first = gateway.complete(_request(), request_id="req-1")
    second = gateway.complete(_request(), request_id="req-1")

    assert first.model_dump(mode="json") == second.model_dump(mode="json")
    assert first.provider.request_id == "req-1"
    assert first.usage.total_tokens == first.usage.prompt_tokens + first.usage.completion_tokens
    assert first.content.startswith("Fake response:")


@pytest.mark.parametrize(
    ("failure", "error_type", "code"),
    [
        ("timeout", LLMProviderTimeout, "LLM_PROVIDER_TIMEOUT"),
        ("unavailable", LLMProviderUnavailable, "LLM_PROVIDER_UNAVAILABLE"),
        ("invalid_request", InvalidLLMRequest, "LLM_INVALID_REQUEST"),
        ("rate_limited", LLMProviderRateLimited, "LLM_PROVIDER_RATE_LIMITED"),
        ("malformed_response", MalformedLLMResponse, "LLM_RESPONSE_MALFORMED"),
    ],
)
def test_fake_gateway_maps_safe_failure_categories(failure: str, error_type: type[Exception], code: str) -> None:
    with pytest.raises(error_type) as error:
        FakeLLMGateway(failure=failure).complete(_request())

    assert isinstance(error.value, LLMGatewayError)
    assert error.value.error_code == code
    assert "secret" not in str(error.value).lower()
    assert "token" not in str(error.value).lower()


def test_fake_gateway_timeout_is_bounded_without_sleep() -> None:
    with pytest.raises(LLMProviderTimeout):
        FakeLLMGateway(latency_seconds=60, timeout_seconds=0.001).complete(_request())


def test_quota_reservation_finalizes_actual_usage() -> None:
    quota = _quota_service()
    principal = _principal()
    response = FakeLLMGateway(quota_service=quota).complete(
        _request(), quota_principal=principal, request_id="quota-success"
    )

    status = quota.token_status(principal, request_id="quota-status")
    assert status.used == response.usage.total_tokens
    assert status.reserved == 0


@pytest.mark.parametrize("failure", ["timeout", "unavailable", "invalid_request"])
def test_provider_failure_releases_quota_reservation(failure: str) -> None:
    quota = _quota_service()
    principal = _principal()
    with pytest.raises(LLMGatewayError):
        FakeLLMGateway(quota_service=quota, failure=failure).complete(
            _request(), quota_principal=principal, request_id="quota-failure"
        )

    status = quota.token_status(principal)
    assert status.used == 0
    assert status.reserved == 0


def test_quota_exceeded_is_mapped_safely() -> None:
    quota = _quota_service(limit=1)
    with pytest.raises(LLMQuotaExceeded) as error:
        FakeLLMGateway(quota_service=quota).complete(_request(), quota_principal=_principal())
    assert error.value.error_code == "LLM_QUOTA_EXCEEDED"


def test_disabled_gateway_has_no_success_fallback() -> None:
    from packages.domain.llm import DisabledLLMGateway, ProviderDisabled

    with pytest.raises(ProviderDisabled) as error:
        DisabledLLMGateway().complete(_request())
    assert error.value.error_code == "LLM_PROVIDER_DISABLED"


def test_llm_contract_serialization_contains_no_secret_fields() -> None:
    serialized = json.dumps(_request().model_dump(mode="json"))
    assert all(secret not in serialized for secret in ("access_token", "refresh_token", "api_key", "service_role_key"))


def test_fake_gateway_does_not_log_prompt_or_require_network(caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch) -> None:
    prompt = "private prompt text that must not be logged"

    def fail_socket(*args, **kwargs):
        raise AssertionError("the fake gateway must not open a network socket")

    monkeypatch.setattr(socket, "socket", fail_socket)
    FakeLLMGateway().complete(_request(prompt))

    assert prompt not in caplog.text
