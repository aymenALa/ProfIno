from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from enum import StrEnum
from hashlib import sha256
from pathlib import PurePosixPath
import re
from typing import Protocol
import unicodedata
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field


MAX_DOCUMENT_SIZE_BYTES = 100 * 1024 * 1024
MAX_DOCUMENT_LIST_LIMIT = 100
MAX_SAFE_DOCUMENT_FILENAME_LENGTH = 255


def normalize_document_filename(filename: str) -> str:
    normalized = unicodedata.normalize("NFKC", filename)
    normalized = "".join(character for character in normalized if unicodedata.category(character) not in {"Cc", "Cf"})
    normalized = re.sub(r"\s+", " ", normalized).strip()
    return normalized[:MAX_SAFE_DOCUMENT_FILENAME_LENGTH]


class DocumentStatus(StrEnum):
    UPLOADED = "uploaded"
    PROCESSING = "processing"
    READY = "ready"
    FAILED = "failed"
    DELETED = "deleted"


class DocumentSourceType(StrEnum):
    UPLOAD = "upload"
    IMPORT = "import"


class DocumentOwner(BaseModel):
    model_config = ConfigDict(extra="forbid")

    principal_type: str = Field(min_length=1, max_length=32)
    principal_id: UUID
    session_id: UUID | None = None

    def key(self) -> tuple[str, UUID, UUID | None]:
        return self.principal_type, self.principal_id, self.session_id


class DocumentRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    owner: DocumentOwner
    conversation_id: UUID | None = None
    original_filename: str = Field(min_length=1, max_length=255)
    storage_path: str | None = Field(default=None, min_length=1, max_length=1024)
    content_type: str = Field(min_length=1, max_length=255)
    size_bytes: int = Field(ge=0, le=MAX_DOCUMENT_SIZE_BYTES)
    checksum_sha256: str = Field(pattern=r"^[0-9a-fA-F]{64}$")
    status: DocumentStatus = DocumentStatus.UPLOADED
    source_type: DocumentSourceType = DocumentSourceType.UPLOAD
    page_count: int | None = Field(default=None, ge=1, le=100_000)
    error_code: str | None = Field(default=None, min_length=1, max_length=128)
    error_message: str | None = Field(default=None, min_length=1, max_length=2_000)
    expires_at: datetime | None = None
    created_at: datetime
    updated_at: datetime
    metadata: dict[str, object] = Field(default_factory=dict)


class DocumentError(Exception):
    status_code = 500
    error_code = "DOCUMENT_ERROR"
    message = "The document could not be processed."
    retryable = False


class DocumentValidationError(DocumentError):
    status_code = 422
    error_code = "DOCUMENT_INVALID"
    message = "The document upload is invalid."


class DocumentNotFound(DocumentError):
    status_code = 404
    error_code = "DOCUMENT_NOT_FOUND"
    message = "The document was not found."


class DocumentProviderTimeout(DocumentError):
    status_code = 504
    error_code = "DOCUMENT_PROVIDER_TIMEOUT"
    message = "The document provider timed out."
    retryable = True


class DocumentProviderUnavailable(DocumentError):
    status_code = 503
    error_code = "DOCUMENT_PROVIDER_UNAVAILABLE"
    message = "The document provider is unavailable."
    retryable = True


class DocumentCleanupFailed(DocumentError):
    status_code = 503
    error_code = "DOCUMENT_CLEANUP_FAILED"
    message = "The document could not be safely finalized."
    retryable = True


class DocumentRepository(Protocol):
    def create(self, document: DocumentRecord, *, access_token: str | None = None) -> DocumentRecord: ...

    def get(
        self,
        document_id: UUID,
        *,
        owner: DocumentOwner,
        access_token: str | None = None,
    ) -> DocumentRecord | None: ...

    def list_owned(
        self,
        *,
        owner: DocumentOwner,
        limit: int,
        access_token: str | None = None,
    ) -> list[DocumentRecord]: ...

    def delete(
        self,
        document_id: UUID,
        *,
        owner: DocumentOwner,
        access_token: str | None = None,
    ) -> DocumentRecord: ...

    def update_status(
        self,
        document_id: UUID,
        *,
        owner: DocumentOwner,
        status: DocumentStatus,
        error_code: str | None = None,
        error_message: str | None = None,
        access_token: str | None = None,
    ) -> DocumentRecord: ...


class ObjectStorage(Protocol):
    def count_existing(
        self,
        paths: list[str],
        *,
        owner: DocumentOwner,
        access_token: str | None = None,
    ) -> int: ...

    def get(
        self,
        path: str,
        *,
        owner: DocumentOwner,
        access_token: str | None = None,
    ) -> bytes: ...

    def put(
        self,
        path: str,
        content: bytes,
        *,
        content_type: str,
        owner: DocumentOwner,
        access_token: str | None = None,
    ) -> None: ...

    def delete(
        self,
        path: str,
        *,
        owner: DocumentOwner,
        access_token: str | None = None,
    ) -> None: ...


class InMemoryDocumentRepository:
    def __init__(self) -> None:
        self._documents: dict[tuple[tuple[str, UUID, UUID | None], UUID], DocumentRecord] = {}

    def create(self, document: DocumentRecord, *, access_token: str | None = None) -> DocumentRecord:
        self._documents[(document.owner.key(), document.id)] = document
        return document

    def get(
        self,
        document_id: UUID,
        *,
        owner: DocumentOwner,
        access_token: str | None = None,
    ) -> DocumentRecord | None:
        return self._documents.get((owner.key(), document_id))

    def list_owned(
        self,
        *,
        owner: DocumentOwner,
        limit: int,
        access_token: str | None = None,
    ) -> list[DocumentRecord]:
        bounded_limit = min(max(limit, 1), MAX_DOCUMENT_LIST_LIMIT)
        documents = [
            document
            for (document_owner, _), document in self._documents.items()
            if document_owner == owner.key() and document.status is not DocumentStatus.DELETED
        ]
        documents.sort(key=lambda item: (item.updated_at, item.created_at, str(item.id)), reverse=True)
        return documents[:bounded_limit]

    def delete(
        self,
        document_id: UUID,
        *,
        owner: DocumentOwner,
        access_token: str | None = None,
    ) -> DocumentRecord:
        document = self._documents.pop((owner.key(), document_id), None)
        if document is None:
            raise DocumentNotFound()
        return document

    def update_status(
        self,
        document_id: UUID,
        *,
        owner: DocumentOwner,
        status: DocumentStatus,
        error_code: str | None = None,
        error_message: str | None = None,
        access_token: str | None = None,
    ) -> DocumentRecord:
        key = (owner.key(), document_id)
        document = self._documents.get(key)
        if document is None:
            raise DocumentNotFound()
        updated = document.model_copy(
            update={
                "status": status,
                "error_code": error_code,
                "error_message": error_message,
                "updated_at": datetime.now().astimezone(),
            }
        )
        self._documents[key] = updated
        return updated


class InMemoryObjectStorage:
    def __init__(self) -> None:
        self._objects: dict[tuple[tuple[str, UUID, UUID | None], str], tuple[str, bytes]] = {}

    def put(
        self,
        path: str,
        content: bytes,
        *,
        content_type: str,
        owner: DocumentOwner,
        access_token: str | None = None,
    ) -> None:
        self._objects[(owner.key(), path)] = (content_type, bytes(content))

    def get(
        self,
        path: str,
        *,
        owner: DocumentOwner,
        access_token: str | None = None,
    ) -> bytes:
        stored = self._objects.get((owner.key(), path))
        if stored is None:
            raise DocumentProviderUnavailable()
        return bytes(stored[1])

    def delete(
        self,
        path: str,
        *,
        owner: DocumentOwner,
        access_token: str | None = None,
    ) -> None:
        self._objects.pop((owner.key(), path), None)

    def has(self, path: str, *, owner: DocumentOwner) -> bool:
        return (owner.key(), path) in self._objects

    def count_existing(self, paths: list[str], *, owner: DocumentOwner, access_token: str | None = None) -> int:
        return sum(1 for path in paths if self.has(path, owner=owner))


def validate_document_input(
    *,
    filename: str,
    content_type: str,
    content: bytes,
    max_size_bytes: int = MAX_DOCUMENT_SIZE_BYTES,
    allowed_extensions: set[str] | None = None,
    allowed_mime_types: set[str] | None = None,
) -> tuple[str, str]:
    if not filename or "\x00" in filename or "/" in filename or "\\" in filename:
        raise DocumentValidationError("The filename is invalid.")
    if filename in {".", ".."} or ".." in PurePosixPath(filename).parts:
        raise DocumentValidationError("The filename is invalid.")
    if len(filename) > 255 or not filename.strip():
        raise DocumentValidationError("The filename is invalid.")
    if len(content) == 0:
        raise DocumentValidationError("The uploaded file is empty.")
    if len(content) > max_size_bytes:
        raise DocumentValidationError("The uploaded file is too large.")

    extension = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    allowed: dict[str, set[str]] = {
        "pdf": {"application/pdf"},
        "txt": {"text/plain"},
        "md": {"text/markdown", "text/plain"},
        "markdown": {"text/markdown", "text/plain"},
        "docx": {"application/vnd.openxmlformats-officedocument.wordprocessingml.document"},
    }
    if allowed_extensions is not None:
        allowed = {extension: mime_types for extension, mime_types in allowed.items() if f".{extension}" in allowed_extensions or extension in allowed_extensions}
    if allowed_mime_types is not None:
        allowed = {extension: mime_types & allowed_mime_types for extension, mime_types in allowed.items()}
    if extension not in allowed or content_type.lower() not in allowed[extension]:
        raise DocumentValidationError("The filename extension and content type are not supported together.")
    return extension, sha256(content).hexdigest()


class DocumentService:
    def __init__(
        self,
        repository: DocumentRepository,
        storage: ObjectStorage,
        *,
        max_size_bytes: int = MAX_DOCUMENT_SIZE_BYTES,
        allowed_extensions: list[str] | None = None,
        allowed_mime_types: list[str] | None = None,
    ) -> None:
        self._repository = repository
        self._storage = storage
        self._max_size_bytes = max_size_bytes
        self._allowed_extensions = set(allowed_extensions) if allowed_extensions else None
        self._allowed_mime_types = set(allowed_mime_types) if allowed_mime_types else None

    def upload(
        self,
        *,
        owner: DocumentOwner,
        filename: str,
        content_type: str,
        content: bytes,
        request_id: str,
        access_token: str | None = None,
    ) -> DocumentRecord:
        extension, checksum = validate_document_input(
            filename=filename,
            content_type=content_type,
            content=content,
            max_size_bytes=self._max_size_bytes,
            allowed_extensions=self._allowed_extensions,
            allowed_mime_types=self._allowed_mime_types,
        )
        document_id = uuid4()
        path = f"documents/{owner.principal_id}/{document_id}.{extension}"
        now = datetime.now().astimezone()
        document = DocumentRecord(
            id=document_id,
            owner=owner,
            original_filename=filename,
            storage_path=path,
            content_type=content_type.lower(),
            size_bytes=len(content),
            checksum_sha256=checksum,
            created_at=now,
            updated_at=now,
        )
        try:
            self._storage.put(
                path,
                content,
                content_type=content_type,
                owner=owner,
                access_token=access_token,
            )
        except DocumentError:
            raise
        except Exception:
            raise DocumentProviderUnavailable() from None
        try:
            return self._repository.create(document, access_token=access_token)
        except Exception as error:
            try:
                self._storage.delete(path, owner=owner, access_token=access_token)
            except Exception:
                raise DocumentCleanupFailed() from None
            if isinstance(error, DocumentError):
                raise
            raise DocumentProviderUnavailable() from None

    def get(
        self,
        document_id: UUID,
        *,
        owner: DocumentOwner,
        access_token: str | None = None,
    ) -> DocumentRecord:
        document = self._repository.get(document_id, owner=owner, access_token=access_token)
        if document is None:
            raise DocumentNotFound()
        return document

    def delete(
        self,
        document_id: UUID,
        *,
        owner: DocumentOwner,
        access_token: str | None = None,
    ) -> DocumentRecord:
        document = self.get(document_id, owner=owner, access_token=access_token)
        deleted = self._repository.delete(document_id, owner=owner, access_token=access_token)
        try:
            if document.storage_path:
                self._storage.delete(
                    document.storage_path,
                    owner=owner,
                    access_token=access_token,
                )
        except Exception:
            raise DocumentCleanupFailed() from None
        return deleted

    def count_existing_storage_objects(
        self,
        documents: list[DocumentRecord],
        *,
        owner: DocumentOwner,
        access_token: str | None = None,
    ) -> int:
        paths = [document.storage_path for document in documents if document.storage_path]
        if not paths:
            return 0
        return self._storage.count_existing(paths, owner=owner, access_token=access_token)
