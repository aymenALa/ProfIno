from __future__ import annotations

import httpx
import pytest
from pydantic import SecretStr

from apps.api.app.config import Settings
from packages.domain.groq import GroqLLMGateway
from packages.domain.llm import (
    FakeLLMGateway,
    InvalidLLMRequest,
    LLMCompletionRequest,
    LLMFinishReason,
    LLMProviderAuthenticationError,
    LLMProviderRateLimited,
    LLMProviderTimeout,
    LLMProviderUnavailable,
    LLMQuotaExceeded,
    MalformedLLMResponse,
    UnsupportedLLMModel,
    create_llm_gateway,
)
from packages.domain.quota import InMemoryQuotaRepository, QuotaPrincipal, QuotaService
from uuid import uuid4


API_KEY = SecretStr("unit-test-placeholder")


def _request() -> LLMCompletionRequest:
    return LLMCompletionRequest(
        model={"provider": "groq", "model": "llama-3.3-70b-versatile"},
        messages=[
            {"role": "system", "content": "Answer briefly."},
            {"role": "user", "content": "What is scoped retrieval?"},
        ],
        parameters={"temperature": 0.4, "top_p": 0.9, "max_output_tokens": 24, "stop": ["END"]},
    )


def _gateway(handler) -> GroqLLMGateway:
    return GroqLLMGateway(
        api_key=API_KEY,
        model="llama-3.3-70b-versatile",
        base_url="https://api.groq.test/openai/v1",
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
    )


def _response(content: str = "Scoped retrieval combines signals.", finish_reason: str = "stop"):
    return httpx.Response(
        200,
        json={
            "id": "chatcmpl-test",
            "model": "llama-3.3-70b-versatile",
            "choices": [{"message": {"role": "assistant", "content": content}, "finish_reason": finish_reason}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
        },
        headers={"x-request-id": "provider-request-id"},
    )


def test_groq_translates_request_and_parses_response_without_network() -> None:
    captured: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["authorization"] = request.headers.get("authorization")
        captured["body"] = request.read()
        return _response()

    result = _gateway(handler).complete(_request(), request_id="request-1")

    assert captured["url"] == "https://api.groq.test/openai/v1/chat/completions"
    assert captured["authorization"] == "Bearer unit-test-placeholder"
    assert b'"model":"llama-3.3-70b-versatile"' in captured["body"]
    assert b'"max_tokens":24' in captured["body"]
    assert result.content == "Scoped retrieval combines signals."
    assert result.finish_reason is LLMFinishReason.STOP
    assert result.usage.total_tokens == 15
    assert result.provider.provider == "groq"
    assert result.provider.request_id == "provider-request-id"


@pytest.mark.parametrize(
    ("finish_reason", "expected"),
    [("length", LLMFinishReason.LENGTH), ("tool_calls", LLMFinishReason.TOOL_CALL), ("content_filter", LLMFinishReason.CONTENT_FILTER)],
)
def test_groq_maps_finish_reasons(finish_reason: str, expected: LLMFinishReason) -> None:
    result = _gateway(lambda request: _response(finish_reason=finish_reason)).complete(_request())
    assert result.finish_reason is expected


@pytest.mark.parametrize(
    ("status", "error_type"),
    [
        (400, InvalidLLMRequest),
        (401, LLMProviderAuthenticationError),
        (403, LLMProviderAuthenticationError),
        (429, LLMProviderRateLimited),
        (404, UnsupportedLLMModel),
        (500, LLMProviderUnavailable),
        (503, LLMProviderUnavailable),
    ],
)
def test_groq_maps_provider_statuses_safely(status: int, error_type: type[Exception]) -> None:
    with pytest.raises(error_type) as error:
        _gateway(lambda request: httpx.Response(status)).complete(_request())

    assert "unit-test-placeholder" not in str(error.value)
    assert "authorization" not in str(error.value).lower()


def test_groq_maps_timeout_and_network_failure() -> None:
    def timeout(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("private transport detail", request=request)

    def network(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("private transport detail", request=request)

    with pytest.raises(LLMProviderTimeout):
        _gateway(timeout).complete(_request())
    with pytest.raises(LLMProviderUnavailable):
        _gateway(network).complete(_request())


@pytest.mark.parametrize(
    "body",
    [{}, {"choices": []}, {"choices": [{"message": {"content": "missing usage"}, "finish_reason": "stop"}]}],
)
def test_groq_rejects_malformed_responses(body: dict[str, object]) -> None:
    with pytest.raises(MalformedLLMResponse):
        _gateway(lambda request: httpx.Response(200, json=body)).complete(_request())


def test_groq_quota_reservation_is_released_on_provider_failure() -> None:
    quota = QuotaService(
        InMemoryQuotaRepository(), request_limit_per_minute=10, token_limit_per_day=100
    )
    principal = QuotaPrincipal(principal_type="anonymous", principal_id=uuid4())
    gateway = GroqLLMGateway(
        api_key=API_KEY,
        model="llama-3.3-70b-versatile",
        http_client=httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(503))),
        quota_service=quota,
    )

    with pytest.raises(LLMProviderUnavailable):
        gateway.complete(_request(), quota_principal=principal)

    status = quota.token_status(principal)
    assert status.used == 0
    assert status.reserved == 0


def test_groq_quota_exceeded_maps_safely() -> None:
    quota = QuotaService(
        InMemoryQuotaRepository(), request_limit_per_minute=10, token_limit_per_day=1
    )
    principal = QuotaPrincipal(principal_type="anonymous", principal_id=uuid4())
    gateway = GroqLLMGateway(
        api_key=API_KEY,
        model="llama-3.3-70b-versatile",
        http_client=httpx.Client(transport=httpx.MockTransport(lambda request: _response())),
        quota_service=quota,
    )

    with pytest.raises(LLMQuotaExceeded) as error:
        gateway.complete(_request(), quota_principal=principal)
    assert error.value.error_code == "LLM_QUOTA_EXCEEDED"


def test_factory_selects_groq_without_falling_back_to_fake(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("LLM_ENABLED", "true")
    monkeypatch.setenv("LLM_PROVIDER", "groq")
    monkeypatch.setenv("LLM_MODEL", "llama-3.3-70b-versatile")
    monkeypatch.setenv("LLM_PROVIDER_API_KEY", "unit-test-placeholder")
    settings = Settings(_env_file=None)

    gateway = create_llm_gateway(settings)

    assert isinstance(gateway, GroqLLMGateway)
    assert not isinstance(gateway, FakeLLMGateway)


def test_groq_request_rejects_wrong_provider_without_request() -> None:
    called = False

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return _response()

    request = LLMCompletionRequest(
        model={"provider": "fake", "model": "deterministic-v1"},
        messages=_request().messages,
        parameters=_request().parameters,
    )
    with pytest.raises(UnsupportedLLMModel):
        _gateway(handler).complete(request)
    assert called is False
