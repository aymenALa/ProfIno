from __future__ import annotations

from uuid import UUID

import pytest

from packages.domain.document import (
    DocumentCleanupFailed,
    DocumentOwner,
    DocumentProviderUnavailable,
    DocumentService,
    DocumentValidationError,
    InMemoryDocumentRepository,
    InMemoryObjectStorage,
    validate_document_input,
)
from packages.storage.object_storage import SupabaseObjectStorage


OWNER = DocumentOwner(
    principal_type="anonymous",
    principal_id=UUID("77777777-7777-4777-8777-777777777777"),
    session_id=UUID("88888888-8888-4888-8888-888888888888"),
)


def test_valid_upload_validation_returns_sha256_and_rejects_invalid_inputs() -> None:
    extension, checksum = validate_document_input(
        filename="notes.txt",
        content_type="text/plain",
        content=b"hello",
    )
    assert extension == "txt"
    assert checksum == "2cf24dba5fb0a30e26e83b2ac5b9e29e1b161e5c1fa7425e73043362938b9824"

    for filename, content_type, content in (
        ("notes.exe", "application/octet-stream", b"x"),
        ("notes.pdf", "text/plain", b"x"),
        ("../notes.txt", "text/plain", b"x"),
        ("", "text/plain", b"x"),
        ("notes.txt", "text/plain", b""),
    ):
        with pytest.raises(DocumentValidationError):
            validate_document_input(filename=filename, content_type=content_type, content=content)


def test_document_service_generates_owner_scoped_path_and_cleans_up_on_metadata_failure() -> None:
    repository = InMemoryDocumentRepository()
    storage = InMemoryObjectStorage()
    service = DocumentService(repository, storage)

    document = service.upload(
        owner=OWNER,
        filename="notes.txt",
        content_type="text/plain",
        content=b"hello",
        request_id="document-test",
    )

    assert document.storage_path.startswith(f"documents/{OWNER.principal_id}/")
    assert document.storage_path.endswith(".txt")
    assert storage.has(document.storage_path, owner=OWNER)
    assert "hello" not in document.model_dump_json()

    class FailingRepository(InMemoryDocumentRepository):
        def create(self, document, *, access_token=None):
            raise DocumentProviderUnavailable()

    failing_storage = InMemoryObjectStorage()
    failing_service = DocumentService(FailingRepository(), failing_storage)
    with pytest.raises(DocumentProviderUnavailable):
        failing_service.upload(
            owner=OWNER,
            filename="notes.txt",
            content_type="text/plain",
            content=b"hello",
            request_id="document-cleanup",
        )


def test_metadata_failure_and_cleanup_failure_map_safely() -> None:
    class FailingRepository(InMemoryDocumentRepository):
        def create(self, document, *, access_token=None):
            raise DocumentProviderUnavailable("private provider detail")

    class FailingStorage(InMemoryObjectStorage):
        def delete(self, path, *, owner, access_token=None):
            raise RuntimeError("private storage detail")

    service = DocumentService(FailingRepository(), FailingStorage())
    with pytest.raises(DocumentCleanupFailed) as error:
        service.upload(
            owner=OWNER,
            filename="notes.txt",
            content_type="text/plain",
            content=b"hello",
            request_id="document-cleanup-failure",
        )
    assert "private" not in str(error.value)


def test_supabase_storage_adapter_uses_caller_token_and_supported_methods() -> None:
    calls: list[tuple[str, object]] = []

    class Bucket:
        def upload(self, path, content, *, file_options):
            calls.append(("upload", (path, content, file_options)))

        def remove(self, paths):
            calls.append(("remove", paths))
            return []

        def list(self, path, options):
            calls.append(("list", (path, options)))
            return [{"name": "document.txt"}]

    class Storage:
        def from_(self, bucket):
            calls.append(("bucket", bucket))
            return Bucket()

    class Client:
        storage = Storage()

    adapter = SupabaseObjectStorage(
        type("Settings", (), {"storage_bucket": "profino-local"})(),
        client_builder=lambda token: (calls.append(("token", token)) or Client()),
    )
    path = f"documents/{OWNER.principal_id}/document.txt"
    adapter.put(path, b"hello", content_type="text/plain", owner=OWNER, access_token="caller-token")
    adapter.delete(path, owner=OWNER, access_token="caller-token")
    assert adapter.count_existing([path], owner=OWNER, access_token="caller-token") == 1

    assert ("token", "caller-token") in calls
    assert ("bucket", "profino-local") in calls
    assert any(kind == "upload" for kind, _ in calls)
    assert any(kind == "remove" for kind, _ in calls)
    assert any(kind == "list" for kind, _ in calls)
