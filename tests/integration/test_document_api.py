from __future__ import annotations

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from apps.api.app.config import AuthBackend, Environment, Settings
from apps.api.app.document_routes import router as document_router
from apps.api.app.main import app
from apps.api.app.main import RequestIDMiddleware
from packages.domain.document import DocumentService, InMemoryDocumentRepository, InMemoryObjectStorage
from packages.domain.identity import IdentitySessionService, InMemoryIdentitySessionStore


@pytest.fixture
def document_app():
    original = {
        "settings": app.state.settings,
        "identity": app.state.identity_session_service,
        "auth_gateway": app.state.auth_gateway,
        "document_repository": getattr(app.state, "document_repository", None),
        "object_storage": getattr(app.state, "object_storage", None),
        "document_service": getattr(app.state, "document_service", None),
    }
    settings = Settings(
        _env_file=None,
        environment=Environment.TEST,
        auth_backend=AuthBackend.MEMORY,
        document_max_size_bytes=100 * 1024 * 1024,
    )
    identity = IdentitySessionService(InMemoryIdentitySessionStore(), session_ttl=timedelta(hours=1))
    repository = InMemoryDocumentRepository()
    storage = InMemoryObjectStorage()
    app.state.settings = settings
    app.state.identity_session_service = identity
    app.state.auth_gateway = object()
    app.state.document_repository = repository
    app.state.object_storage = storage
    app.state.document_service = DocumentService(repository, storage)
    try:
        with TestClient(app) as client:
            yield client, storage
    finally:
        app.state.settings = original["settings"]
        app.state.identity_session_service = original["identity"]
        app.state.auth_gateway = original["auth_gateway"]
        app.state.document_repository = original["document_repository"]
        app.state.object_storage = original["object_storage"]
        app.state.document_service = original["document_service"]


def _session(client: TestClient) -> None:
    response = client.post("/api/v1/sessions/anonymous")
    assert response.status_code == 201


def test_upload_get_delete_is_owner_scoped_and_safe(document_app) -> None:
    client, storage = document_app
    _session(client)
    response = client.post(
        "/api/v1/documents",
        files={"file": ("notes.txt", b"hello document", "text/plain")},
        headers={"x-request-id": "document-upload-1"},
    )

    assert response.status_code == 201
    payload = response.json()
    assert payload["original_filename"] == "notes.txt"
    assert payload["content_type"] == "text/plain"
    assert payload["status"] == "uploaded"
    assert payload["request_id"] == "document-upload-1"
    assert "storage_path" not in response.text
    assert "hello document" not in response.text
    assert "access_token" not in response.text
    assert "profino_session" not in response.text

    document_id = payload["id"]
    fetched = client.get(f"/api/v1/documents/{document_id}")
    assert fetched.status_code == 200
    assert fetched.json()["id"] == document_id

    deleted = client.delete(f"/api/v1/documents/{document_id}")
    assert deleted.status_code == 200
    assert client.get(f"/api/v1/documents/{document_id}").status_code == 404
    assert not any(storage._objects.values())


def test_anonymous_sessions_are_isolated_and_invalid_uploads_are_rejected(document_app) -> None:
    client, _ = document_app
    _session(client)
    created = client.post(
        "/api/v1/documents",
        files={"file": ("notes.md", b"# heading", "text/markdown")},
    )
    assert created.status_code == 201
    document_id = created.json()["id"]

    client.post("/api/v1/sessions/anonymous")
    cross_user = client.get(f"/api/v1/documents/{document_id}")
    assert cross_user.status_code == 404
    assert cross_user.json()["error_code"] == "DOCUMENT_NOT_FOUND"

    invalid = client.post(
        "/api/v1/documents",
        files={"file": ("malware.exe", b"x", "application/octet-stream")},
    )
    assert invalid.status_code == 422
    assert invalid.json()["error_code"] == "DOCUMENT_INVALID"


def test_owned_document_library_is_bounded_safe_and_deterministically_ordered(document_app) -> None:
    client, _ = document_app
    _session(client)
    first = client.post("/api/v1/documents", files={"file": ("first.txt", b"first", "text/plain")})
    second = client.post("/api/v1/documents", files={"file": ("second.txt", b"second", "text/plain")})
    assert first.status_code == 201 and second.status_code == 201

    listed = client.get("/api/v1/documents?limit=1", headers={"x-request-id": "library-1"})
    assert listed.status_code == 200
    payload = listed.json()
    assert payload["limit"] == 1
    assert len(payload["documents"]) == 1
    assert payload["request_id"] == "library-1"
    assert "owner_id" not in listed.text
    assert "storage_path" not in listed.text
    assert payload["documents"][0]["original_filename"] == "second.txt"
    assert "first document" not in listed.text and "second document" not in listed.text


def test_document_library_isolation_and_safe_selection_boundary(document_app) -> None:
    client, _ = document_app
    _session(client)
    created = client.post("/api/v1/documents", files={"file": ("owned.txt", b"owned", "text/plain")})
    assert created.status_code == 201
    document_id = created.json()["id"]

    client.post("/api/v1/sessions/anonymous")
    listed = client.get("/api/v1/documents")
    assert listed.status_code == 200
    assert listed.json()["documents"] == []
    assert "owned.txt" not in listed.text
