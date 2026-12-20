from __future__ import annotations

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from apps.api.app.config import AuthBackend, Environment, Settings
from apps.api.app.main import app
from packages.db.document_chunk_repository import InMemoryDocumentChunkRepository
from packages.domain.chunking import DocumentChunkingService
from packages.domain.document import DocumentService, InMemoryDocumentRepository, InMemoryObjectStorage
from packages.domain.embedding import FakeEmbeddingGateway
from packages.domain.indexing import DocumentIndexingService
from packages.domain.identity import IdentitySessionService, InMemoryIdentitySessionStore
from packages.extraction.parsers import create_document_extraction_service


@pytest.fixture
def indexing_app():
    original = {name: getattr(app.state, name, None) for name in (
        "settings", "identity_session_service", "auth_gateway", "document_repository",
        "object_storage", "document_service", "document_extraction_service",
        "document_chunking_service", "embedding_gateway", "document_chunk_repository",
        "document_indexing_service",
    )}
    settings = Settings(
        _env_file=None,
        environment=Environment.TEST,
        auth_backend=AuthBackend.MEMORY,
        embedding_enabled=True,
        embedding_provider="fake",
        embedding_model="deterministic-v1",
    )
    identity = IdentitySessionService(InMemoryIdentitySessionStore(), session_ttl=timedelta(hours=1))
    documents = InMemoryDocumentRepository()
    storage = InMemoryObjectStorage()
    chunks = InMemoryDocumentChunkRepository(embedding_dimension=32)
    app.state.settings = settings
    app.state.identity_session_service = identity
    app.state.auth_gateway = object()
    app.state.document_repository = documents
    app.state.object_storage = storage
    app.state.document_service = DocumentService(documents, storage)
    app.state.document_extraction_service = create_document_extraction_service()
    app.state.document_chunking_service = DocumentChunkingService()
    app.state.embedding_gateway = FakeEmbeddingGateway(dimension=32)
    app.state.document_chunk_repository = chunks
    app.state.document_indexing_service = DocumentIndexingService(
        documents,
        storage,
        app.state.document_extraction_service,
        app.state.document_chunking_service,
        app.state.embedding_gateway,
        chunks,
        embedding_provider="fake",
        embedding_model="deterministic-v1",
        embedding_dimension=32,
        embedding_max_input_chars=100_000,
        embedding_max_batch_size=32,
        max_input_bytes=settings.document_max_size_bytes,
        max_output_chars=settings.document_max_extracted_text_chars,
    )
    try:
        with TestClient(app) as client:
            yield client, chunks
    finally:
        for name, value in original.items():
            setattr(app.state, name, value)


def test_index_endpoint_requires_identity_and_returns_safe_metadata(indexing_app) -> None:
    client, chunks = indexing_app
    missing = client.post("/api/v1/documents/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa/index")
    assert missing.status_code == 401

    session = client.post("/api/v1/sessions/anonymous", headers={"x-request-id": "index-session"})
    assert session.status_code == 201
    uploaded = client.post(
        "/api/v1/documents",
        files={"file": ("notes.md", b"# Heading\n\nIndexed body", "text/markdown")},
    )
    assert uploaded.status_code == 201
    document_id = uploaded.json()["id"]

    response = client.post(
        f"/api/v1/documents/{document_id}/index",
        headers={"x-request-id": "index-api-1"},
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ready"
    assert payload["request_id"] == "index-api-1"
    assert payload["chunk_count"] == payload["embedded_count"]
    assert payload["embedding_dimension"] == 32
    assert "Indexed body" not in response.text
    assert "token" not in response.text.lower()
    assert payload["chunk_count"] > 0
