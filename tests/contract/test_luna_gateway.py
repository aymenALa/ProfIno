from __future__ import annotations

import httpx
import pytest
from pydantic import SecretStr

from apps.api.app.config import Settings
from packages.domain.llm import (
    FakeLLMGateway,
    InvalidLLMRequest,
    LLMCompletionRequest,
    LLMGenerationParameters,
    LLMMessage,
    LLMMessageRole,
    LLMModelIdentifier,
    LLMProviderAuthenticationError,
    LLMProviderRateLimited,
    LLMProviderTimeout,
    LLMProviderUnavailable,
    MalformedLLMResponse,
    create_llm_gateway,
)
from packages.domain.luna import LunaLLMGateway
from packages.domain.quota import InMemoryQuotaRepository, QuotaPrincipal, QuotaService


PRINCIPAL = QuotaPrincipal(
    principal_type="anonymous",
    principal_id="11111111-1111-4111-8111-111111111111",
    session_id="22222222-2222-4222-8222-222222222222",
)


def _request() -> LLMCompletionRequest:
    return LLMCompletionRequest(
        model=LLMModelIdentifier(provider="luna", model="gpt-6-luna"),
        messages=[LLMMessage(role=LLMMessageRole.USER, content="Explain this safely.")],
        parameters=LLMGenerationParameters(max_output_tokens=32),
    )


def _gateway(handler, *, quota_service=None) -> tuple[LunaLLMGateway, list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def recording(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return handler(request)

    client = httpx.Client(transport=httpx.MockTransport(recording))
    return (
        LunaLLMGateway(
            api_key=SecretStr("xpl_" + "a" * 40),
            model="gpt-6-luna",
            http_client=client,
            quota_service=quota_service,
        ),
        seen,
    )


def test_luna_is_not_the_default_and_factory_is_native_fake_locally() -> None:
    settings = Settings(_env_file=None)

    assert settings.llm_provider == "fake"
    assert isinstance(create_llm_gateway(settings), FakeLLMGateway)


def test_luna_configuration_requires_a_dedicated_backend_only_key() -> None:
    with pytest.raises(ValueError, match="LUNA_API_KEY"):
        Settings(_env_file=None, llm_enabled=True, llm_provider="luna", llm_model="gpt-6-luna")


def test_luna_rejects_unverified_endpoint_hosts() -> None:
    with pytest.raises(InvalidLLMRequest):
        LunaLLMGateway(
            api_key=SecretStr("xpl_" + "a" * 40),
            model="gpt-6-luna",
            base_url="https://example.invalid/v1",
        )


def test_luna_normalizes_documented_chat_completion_shape_without_network() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        body = request.read().decode()
        assert request.url.path == "/v1/chat/completions"
        assert request.headers.get("Authorization") is not None
        assert "xpl_" not in body
        assert '"max_attempts_per_route":1' in body.replace(" ", "")
        assert '"allow_fallbacks":false' in body.replace(" ", "")
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-local-fixture",
                "model": "gpt-6-luna",
                "choices": [{"message": {"content": "A bounded answer."}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 4, "completion_tokens": 4, "total_tokens": 8},
            },
        )

    gateway, seen = _gateway(handler)
    response = gateway.complete(_request(), quota_principal=PRINCIPAL, request_id="luna-contract")

    assert response.content == "A bounded answer."
    assert response.provider.provider == "luna"
    assert len(seen) == 1
    assert "Authorization" not in response.model_dump_json()


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        (401, LLMProviderAuthenticationError),
        (429, LLMProviderRateLimited),
        (500, LLMProviderUnavailable),
    ],
)
def test_luna_maps_provider_statuses_without_exposing_bodies(status, expected) -> None:
    gateway, _ = _gateway(lambda request: httpx.Response(status, text="sensitive provider body"))

    with pytest.raises(expected):
        gateway.complete(_request(), quota_principal=PRINCIPAL, request_id="luna-failure")


def test_luna_maps_timeout_and_malformed_responses_safely() -> None:
    def timeout_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("provider detail must not escape", request=request)

    timeout_gateway, _ = _gateway(timeout_handler)
    with pytest.raises(LLMProviderTimeout):
        timeout_gateway.complete(_request(), quota_principal=PRINCIPAL, request_id="luna-timeout")

    malformed_gateway, _ = _gateway(lambda request: httpx.Response(200, json={"choices": []}))
    with pytest.raises(MalformedLLMResponse):
        malformed_gateway.complete(_request(), quota_principal=PRINCIPAL, request_id="luna-malformed")


def test_luna_quota_is_reserved_and_finalized_per_completion() -> None:
    repository = InMemoryQuotaRepository()
    quota = QuotaService(repository, request_limit_per_minute=10, token_limit_per_day=1_000)
    gateway, _ = _gateway(
        lambda request: httpx.Response(
            200,
            json={
                "model": "gpt-6-luna",
                "choices": [{"message": {"content": "Answer"}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 3, "completion_tokens": 2, "total_tokens": 5},
            },
        ),
        quota_service=quota,
    )

    gateway.complete(_request(), quota_principal=PRINCIPAL, request_id="luna-quota")
    used, reserved = repository.token_totals(PRINCIPAL.quota_key(), quota._now())
    assert used == 5
    assert reserved == 0
