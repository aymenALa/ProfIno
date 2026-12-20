from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import Protocol
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from .chunking import DocumentChunk
from .document import DocumentOwner
from .embedding import EmbeddingVector


class DocumentChunkRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    owner: DocumentOwner
    chunk: DocumentChunk
    embedding_model: str | None = Field(default=None, min_length=1, max_length=128)
    embedding: EmbeddingVector | None = None
    created_at: datetime
    updated_at: datetime


class ChunkPersistenceError(Exception):
    status_code = 503
    error_code = "CHUNK_PERSISTENCE_FAILED"
    retryable = True


class ChunkNotFound(ChunkPersistenceError):
    status_code = 404
    error_code = "CHUNK_NOT_FOUND"
    retryable = False


class ChunkValidationError(ChunkPersistenceError):
    status_code = 422
    error_code = "CHUNK_INVALID"
    retryable = False


class ChunkOwnerMismatch(ChunkValidationError):
    error_code = "CHUNK_OWNER_MISMATCH"


class ChunkDimensionMismatch(ChunkValidationError):
    error_code = "CHUNK_DIMENSION_MISMATCH"


class ChunkProviderTimeout(ChunkPersistenceError):
    status_code = 504
    error_code = "CHUNK_PROVIDER_TIMEOUT"


class ChunkProviderUnavailable(ChunkPersistenceError):
    error_code = "CHUNK_PROVIDER_UNAVAILABLE"


class DocumentChunkRepository(Protocol):
    def create(
        self,
        chunk: DocumentChunk,
        *,
        owner: DocumentOwner,
        access_token: str | None = None,
        embedding_model: str | None = None,
        embedding: EmbeddingVector | None = None,
    ) -> DocumentChunkRecord: ...

    def create_batch(
        self,
        chunks: Sequence[DocumentChunk],
        *,
        owner: DocumentOwner,
        access_token: str | None = None,
    ) -> list[DocumentChunkRecord]: ...

    def list_for_document(
        self,
        document_id: UUID,
        *,
        owner: DocumentOwner,
        access_token: str | None = None,
    ) -> list[DocumentChunkRecord]: ...

    def delete_for_document(
        self,
        document_id: UUID,
        *,
        owner: DocumentOwner,
        access_token: str | None = None,
    ) -> int: ...

    def update_embedding(
        self,
        chunk_id: UUID,
        *,
        owner: DocumentOwner,
        model: str,
        embedding: EmbeddingVector,
        access_token: str | None = None,
    ) -> DocumentChunkRecord: ...

    def list_by_owner(
        self,
        *,
        owner: DocumentOwner,
        access_token: str | None = None,
    ) -> list[DocumentChunkRecord]: ...
