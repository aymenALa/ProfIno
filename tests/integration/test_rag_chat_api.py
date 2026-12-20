from __future__ import annotations

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from apps.api.app.config import AuthBackend, Environment, Settings
from apps.api.app.main import app
from packages.db.document_chunk_repository import InMemoryDocumentChunkRepository
from packages.domain.context import DeterministicContextAssembler
from packages.domain.conversation import InMemoryConversationRepository, InMemoryMessageRepository
from packages.domain.embedding import FakeEmbeddingGateway
from packages.domain.identity import IdentitySessionService, InMemoryIdentitySessionStore
from packages.domain.llm import FakeLLMGateway
from packages.domain.quota import InMemoryQuotaRepository, QuotaService
from packages.domain.rag import RAGChatService
from packages.domain.retrieval import InMemoryHybridRetriever


@pytest.fixture
def rag_app():
    names = [
        "settings", "identity_session_service", "llm_gateway", "quota_service",
        "conversation_repository", "message_repository", "embedding_gateway",
        "document_chunk_repository", "retrieval_repository", "rag_chat_service",
    ]
    original = {name: getattr(app.state, name, None) for name in names}
    settings = Settings(
        _env_file=None,
        environment=Environment.TEST,
        auth_backend=AuthBackend.MEMORY,
        request_quota_per_minute=10,
        token_quota_per_day=10_000,
        llm_provider="fake",
        llm_model="deterministic-v1",
        llm_enabled=True,
        embedding_provider="fake",
        embedding_model="deterministic-v1",
        embedding_enabled=True,
    )
    identity = IdentitySessionService(InMemoryIdentitySessionStore(), session_ttl=timedelta(hours=1))
    quota = QuotaService(InMemoryQuotaRepository(), request_limit_per_minute=10, token_limit_per_day=10_000)
    conversations = InMemoryConversationRepository()
    messages = InMemoryMessageRepository()
    chunks = InMemoryDocumentChunkRepository(embedding_dimension=32)
    embedding = FakeEmbeddingGateway()
    llm = FakeLLMGateway(quota_service=quota)
    app.state.settings = settings
    app.state.identity_session_service = identity
    app.state.quota_service = quota
    app.state.llm_gateway = llm
    app.state.conversation_repository = conversations
    app.state.message_repository = messages
    app.state.embedding_gateway = embedding
    app.state.document_chunk_repository = chunks
    app.state.retrieval_repository = InMemoryHybridRetriever(chunks)
    app.state.rag_chat_service = RAGChatService(
        conversations, messages, embedding, app.state.retrieval_repository,
        DeterministicContextAssembler(), llm, quota,
        embedding_provider="fake", embedding_model="deterministic-v1",
        llm_provider="fake", llm_model="deterministic-v1", max_output_tokens=32,
    )
    try:
        with TestClient(app) as client:
            yield client
    finally:
        for name, value in original.items():
            setattr(app.state, name, value)


def test_rag_turn_creates_owned_conversation_and_returns_safe_zero_result(rag_app: TestClient) -> None:
    assert rag_app.post("/api/v1/conversations/rag-turns", json={"query": "missing identity"}).status_code == 401
    assert rag_app.post("/api/v1/sessions/anonymous").status_code == 201

    response = rag_app.post(
        "/api/v1/conversations/rag-turns",
        json={"query": "Explain indexed documents", "mode": "hybrid"},
        headers={"x-request-id": "rag-api-1"},
    )

    assert response.status_code == 201
    payload = response.json()
    assert payload["diagnostics"]["empty_retrieval"] is True
    assert payload["answer"]["citations"] == []
    assert payload["diagnostics"]["request_id"] == "rag-api-1"
    assert response.headers["x-request-id"] == "rag-api-1"
    assert all(secret not in response.text for secret in ("access_token", "refresh_token", "profino_session", "service_role"))


def test_rag_turn_rejects_unknown_fields_and_preserves_conversation_ownership(rag_app: TestClient) -> None:
    rag_app.post("/api/v1/sessions/anonymous")
    unknown = rag_app.post("/api/v1/conversations/rag-turns", json={"query": "hello", "owner_id": "secret"})
    assert unknown.status_code == 422
    assert "secret" not in unknown.text

    created = rag_app.post("/api/v1/conversations/rag-turns", json={"query": "owned"}).json()
    rag_app.cookies.clear()
    rag_app.post("/api/v1/sessions/anonymous")
    denied = rag_app.post(
        "/api/v1/conversations/rag-turns",
        json={"conversation_id": created["conversation_id"], "query": "cross user"},
    )
    assert denied.status_code == 403
    assert denied.json()["detail"]["error_code"] == "RAG_CONVERSATION_OWNERSHIP_DENIED"
