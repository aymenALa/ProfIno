from __future__ import annotations

import json
import socket

import httpx
import pytest
from pydantic import SecretStr, ValidationError

from packages.domain.llm import FakeLLMGateway, LLMGenerationParameters, LLMMessage, LLMMessageRole, LLMModelIdentifier
from packages.domain.runtime import (
    AnythingLLMRuntime,
    NativeRAGRuntime,
    RuntimeCompletionRequest,
    runtime_configuration_status,
    create_rag_runtime,
)
from apps.api.app.config import Settings
from tests.contract.fixtures.anythingllm import FakeAnythingLLMTransport, oversized_sources


def _request() -> RuntimeCompletionRequest:
    return RuntimeCompletionRequest(
        question="What is scoped retrieval?",
        model=LLMModelIdentifier(provider="fake", model="deterministic-v1"),
        parameters=LLMGenerationParameters(max_output_tokens=12),
        grounded_context="bounded internal evidence",
        citations=[{"ordinal": 0, "source_format": "txt", "document_filename": "Study Notes", "page_number": 1, "final_score": 0.8}],
        messages=[LLMMessage(role=LLMMessageRole.USER, content="What is scoped retrieval?")],
    )


def test_default_runtime_is_native_and_preserves_fake_response() -> None:
    settings = Settings(_env_file=None)
    runtime = create_rag_runtime(settings, FakeLLMGateway())

    assert isinstance(runtime, NativeRAGRuntime)
    first = runtime.complete(_request(), request_id="runtime-1")
    second = runtime.complete(_request(), request_id="runtime-1")
    assert first.model_dump(mode="json") == second.model_dump(mode="json")
    assert first.provider.provider == "fake"
    assert first.graph_focus_hint is None


def test_native_runtime_is_disabled_from_anythingllm_and_makes_no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail_socket(*args, **kwargs):
        raise AssertionError("placeholder runtime must not open a socket")

    monkeypatch.setattr(socket, "socket", fail_socket)
    runtime = create_rag_runtime(Settings(_env_file=None), FakeLLMGateway())
    assert isinstance(runtime, NativeRAGRuntime)
    assert runtime.complete(_request()).provider.provider == "fake"


def test_anythingllm_success_is_normalized_and_citations_are_verified() -> None:
    transport = FakeAnythingLLMTransport(
        {
            "type": "textResponse",
            "version": "1",
            "textResponse": "A bounded answer.",
            "sources": [
                {"filename": "Study Notes", "page": 1, "id": "untrusted-provider-id"},
                {"filename": "Other Document", "page": 1},
            ],
        }
    )

    runtime = AnythingLLMRuntime(
        endpoint="http://127.0.0.1:3001",
        workspace_slug="profino",
        api_key=SecretStr("placeholder-only"),
        http_client=httpx.Client(transport=transport),
    )
    response = runtime.complete(_request(), request_id="request-1")

    assert response.content == "A bounded answer."
    assert response.provider.provider == "anythingllm"
    assert len(response.citations) == 1
    assert response.citations[0].document_filename == "Study Notes"
    assert "untrusted-provider-id" not in response.model_dump_json()
    assert transport.last_request == {
        "method": "POST",
        "path": "/api/v1/workspace/profino/chat",
        "workspace_slug": "profino",
        "body_keys": ["message", "mode", "sessionId"],
        "message_length": len("What is scoped retrieval?"),
        "authorization_present": True,
    }


@pytest.mark.parametrize(
    ("status", "error_code"),
    [(401, "RUNTIME_PROVIDER_AUTHENTICATION_FAILED"), (429, "RUNTIME_PROVIDER_RATE_LIMITED"), (422, "RUNTIME_INVALID_REQUEST"), (503, "RUNTIME_PROVIDER_SERVER_ERROR")],
)
def test_anythingllm_status_errors_are_safe(status: int, error_code: str) -> None:
    runtime = AnythingLLMRuntime(
        endpoint="http://127.0.0.1:3001",
        workspace_slug="profino",
        api_key=SecretStr("placeholder-only"),
        http_client=httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(status, request=request))),
    )
    with pytest.raises(Exception) as error:
        runtime.complete(_request())
    assert getattr(error.value, "error_code", None) == error_code
    assert "placeholder-only" not in str(error.value)


def test_anythingllm_transport_and_response_failures_are_safe() -> None:
    def timeout(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("private transport detail", request=request)

    timeout_runtime = AnythingLLMRuntime(
        endpoint="http://127.0.0.1:3001", workspace_slug="profino", api_key=SecretStr("placeholder-only"),
        http_client=httpx.Client(transport=httpx.MockTransport(timeout)),
    )
    with pytest.raises(Exception) as error:
        timeout_runtime.complete(_request())
    assert getattr(error.value, "error_code", None) == "RUNTIME_PROVIDER_TIMEOUT"

    def connection(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("private transport detail", request=request)

    connection_runtime = AnythingLLMRuntime(
        endpoint="http://127.0.0.1:3001", workspace_slug="profino", api_key=SecretStr("placeholder-only"),
        http_client=httpx.Client(transport=httpx.MockTransport(connection)),
    )
    with pytest.raises(Exception) as error:
        connection_runtime.complete(_request())
    assert getattr(error.value, "error_code", None) == "RUNTIME_PROVIDER_UNAVAILABLE"

    malformed_runtime = AnythingLLMRuntime(
        endpoint="http://127.0.0.1:3001", workspace_slug="profino", api_key=SecretStr("placeholder-only"),
        http_client=httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(200, text="not-json", request=request))),
    )
    with pytest.raises(Exception) as error:
        malformed_runtime.complete(_request())
    assert getattr(error.value, "error_code", None) == "RUNTIME_RESPONSE_MALFORMED"

    missing_answer_runtime = AnythingLLMRuntime(
        endpoint="http://127.0.0.1:3001", workspace_slug="profino", api_key=SecretStr("placeholder-only"),
        http_client=httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(200, json={"sources": []}, request=request))),
    )
    with pytest.raises(Exception) as error:
        missing_answer_runtime.complete(_request())
    assert getattr(error.value, "error_code", None) == "RUNTIME_ANSWER_MISSING"


def test_anythingllm_rejects_unsupported_version_oversized_response_and_sources() -> None:
    version_runtime = AnythingLLMRuntime(
        endpoint="http://127.0.0.1:3001", workspace_slug="profino", api_key=SecretStr("placeholder-only"),
        http_client=httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(200, json={"version": "2", "textResponse": "answer"}, request=request))),
    )
    with pytest.raises(Exception) as error:
        version_runtime.complete(_request())
    assert getattr(error.value, "error_code", None) == "RUNTIME_RESPONSE_MALFORMED"

    oversized_runtime = AnythingLLMRuntime(
        endpoint="http://127.0.0.1:3001", workspace_slug="profino", api_key=SecretStr("placeholder-only"),
        http_client=httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(200, content=b"x" * (1_000_001), request=request))),
    )
    with pytest.raises(Exception) as error:
        oversized_runtime.complete(_request())
    assert getattr(error.value, "error_code", None) == "RUNTIME_RESPONSE_MALFORMED"

    sources_runtime = AnythingLLMRuntime(
        endpoint="http://127.0.0.1:3001", workspace_slug="profino", api_key=SecretStr("placeholder-only"),
        http_client=httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(200, json={"textResponse": "answer", "sources": oversized_sources()}, request=request))),
    )
    with pytest.raises(Exception) as error:
        sources_runtime.complete(_request())
    assert getattr(error.value, "error_code", None) == "RUNTIME_RESPONSE_MALFORMED"


def test_runtime_request_and_response_do_not_serialize_credentials() -> None:
    payload = json.dumps(_request().model_dump(mode="json"))
    assert all(secret not in payload for secret in ("access_token", "refresh_token", "api_key", "owner_id", "storage_path"))


def test_unsupported_runtime_selection_is_rejected() -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, runtime_provider="unsupported")


def test_anythingllm_selection_reports_incomplete_configuration_without_startup_failure() -> None:
    settings = Settings(_env_file=None, runtime_provider="anythingllm")
    assert runtime_configuration_status(settings) == (False, "not_configured")
