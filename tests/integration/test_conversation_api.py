from __future__ import annotations

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from apps.api.app.config import AuthBackend, Environment, Settings
from apps.api.app.main import app
from packages.domain.conversation import ChatTurnService, InMemoryConversationRepository, InMemoryMessageRepository
from packages.domain.identity import IdentitySessionService, InMemoryIdentitySessionStore
from packages.domain.llm import FakeLLMGateway
from packages.domain.quota import InMemoryQuotaRepository, QuotaService


@pytest.fixture
def chat_app():
    original = {
        "settings": app.state.settings,
        "identity": app.state.identity_session_service,
        "gateway": app.state.llm_gateway,
        "quota": app.state.quota_service,
        "chat": app.state.chat_turn_service,
    }
    settings = Settings(
        _env_file=None,
        environment=Environment.TEST,
        auth_backend=AuthBackend.MEMORY,
        request_quota_per_minute=10,
        token_quota_per_day=10_000,
        llm_provider="fake",
        llm_model="deterministic-v1",
        llm_enabled=True,
    )
    identity = IdentitySessionService(InMemoryIdentitySessionStore(), session_ttl=timedelta(hours=1))
    quota = QuotaService(InMemoryQuotaRepository(), request_limit_per_minute=10, token_limit_per_day=10_000)
    gateway = FakeLLMGateway(quota_service=quota)
    app.state.settings = settings
    app.state.identity_session_service = identity
    app.state.llm_gateway = gateway
    app.state.quota_service = quota
    app.state.chat_turn_service = ChatTurnService(
        InMemoryConversationRepository(),
        InMemoryMessageRepository(),
        gateway,
        quota,
        provider="fake",
        model="deterministic-v1",
    )
    try:
        with TestClient(app) as client:
            yield client
    finally:
        for name, value in original.items():
            setattr(app.state, {"identity": "identity_session_service", "gateway": "llm_gateway", "quota": "quota_service", "chat": "chat_turn_service"}.get(name, name), value)


def _session(client: TestClient) -> None:
    response = client.post("/api/v1/sessions/anonymous")
    assert response.status_code == 201


def test_successful_chat_turn_propagates_request_id_and_is_safe(chat_app: TestClient) -> None:
    _session(chat_app)
    response = chat_app.post(
        "/api/v1/conversations/turns",
        json={"message": "How does scoped retrieval work?"},
        headers={"x-request-id": "chat-request-1"},
    )

    assert response.status_code == 201
    payload = response.json()
    assert payload["request_id"] == "chat-request-1"
    assert payload["generation"]["provider"] == "fake"
    assert response.headers["x-request-id"] == "chat-request-1"
    assert "access_token" not in response.text
    assert "refresh_token" not in response.text
    assert "profino_session" not in response.text


def test_chat_turn_rejects_missing_identity_and_unknown_fields(chat_app: TestClient) -> None:
    missing = chat_app.post("/api/v1/conversations/turns", json={"message": "hello"})
    assert missing.status_code == 401
    assert missing.json()["detail"]["error_code"] == "REQUEST_IDENTITY_MISSING"

    _session(chat_app)
    unknown = chat_app.post("/api/v1/conversations/turns", json={"message": "hello", "token": "secret"})
    assert unknown.status_code == 422
    assert "secret" not in unknown.text


def test_chat_turn_rejects_cross_session_conversation(chat_app: TestClient) -> None:
    _session(chat_app)
    first = chat_app.post("/api/v1/conversations/turns", json={"message": "owner A"}).json()
    conversation_id = first["conversation_id"]
    chat_app.cookies.clear()
    _session(chat_app)

    response = chat_app.post(
        "/api/v1/conversations/turns",
        json={"conversation_id": conversation_id, "message": "owner B"},
    )
    assert response.status_code == 403
    assert response.json()["detail"]["error_code"] == "CONVERSATION_OWNERSHIP_DENIED"


def test_conversation_history_returns_ordered_safe_messages(chat_app: TestClient) -> None:
    _session(chat_app)
    created = chat_app.post(
        "/api/v1/conversations/turns",
        json={"message": "history request"},
        headers={"x-request-id": "history-create"},
    )
    conversation_id = created.json()["conversation_id"]

    response = chat_app.get(
        f"/api/v1/conversations/{conversation_id}",
        headers={"x-request-id": "history-read"},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["request_id"] == "history-read"
    assert payload["conversation"]["id"] == conversation_id
    assert [message["role"] for message in payload["messages"]] == ["user", "assistant"]
    assert "owner" not in response.text
    assert "access_token" not in response.text
    assert "profino_session" not in response.text


def test_conversation_history_rejects_unknown_conversation(chat_app: TestClient) -> None:
    _session(chat_app)
    response = chat_app.get("/api/v1/conversations/00000000-0000-0000-0000-000000000019")

    assert response.status_code == 404
    assert response.json()["detail"]["error_code"] == "CONVERSATION_NOT_FOUND"


def test_delete_conversation_removes_owned_history_and_propagates_request_id(chat_app: TestClient) -> None:
    _session(chat_app)
    created = chat_app.post("/api/v1/conversations/turns", json={"message": "delete me"})
    conversation_id = created.json()["conversation_id"]

    deleted = chat_app.delete(
        f"/api/v1/conversations/{conversation_id}",
        headers={"x-request-id": "delete-1"},
    )

    assert deleted.status_code == 200
    assert deleted.json() == {
        "status": "deleted",
        "conversation_id": conversation_id,
        "request_id": "delete-1",
    }
    assert deleted.headers["x-request-id"] == "delete-1"
    assert chat_app.get(f"/api/v1/conversations/{conversation_id}").status_code == 404


def test_delete_conversation_rejects_missing_and_cross_session_ownership(chat_app: TestClient) -> None:
    _session(chat_app)
    missing = chat_app.delete("/api/v1/conversations/00000000-0000-0000-0000-000000000019")
    assert missing.status_code == 404
    assert missing.json()["detail"]["error_code"] == "CONVERSATION_NOT_FOUND"

    created = chat_app.post("/api/v1/conversations/turns", json={"message": "owner A"}).json()
    chat_app.cookies.clear()
    _session(chat_app)
    cross_user = chat_app.delete(f"/api/v1/conversations/{created['conversation_id']}")
    assert cross_user.status_code == 403
    assert cross_user.json()["detail"]["error_code"] == "CONVERSATION_OWNERSHIP_DENIED"
    assert "profino_session" not in cross_user.text


@pytest.mark.parametrize(
    ("failure", "status", "code"),
    [("timeout", 504, "LLM_PROVIDER_TIMEOUT"), ("unavailable", 503, "LLM_PROVIDER_UNAVAILABLE"), ("malformed_response", 502, "LLM_RESPONSE_MALFORMED")],
)
def test_provider_failures_are_safe_and_typed(chat_app: TestClient, failure: str, status: int, code: str) -> None:
    _session(chat_app)
    chat_app.app.state.chat_turn_service._gateway = FakeLLMGateway(failure=failure)
    response = chat_app.post("/api/v1/conversations/turns", json={"message": "safe failure"})

    assert response.status_code == status
    assert response.json()["detail"]["error_code"] == code
    assert "safe failure" not in response.text
