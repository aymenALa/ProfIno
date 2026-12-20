from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from .chunking import DocumentChunkingService
from .document import (
    DocumentError,
    DocumentNotFound,
    DocumentOwner,
    DocumentProviderTimeout,
    DocumentProviderUnavailable,
    DocumentRepository,
    DocumentStatus,
    ObjectStorage,
)
from .document_chunks import ChunkPersistenceError, DocumentChunkRepository
from .embedding import (
    BatchEmbeddingRequest,
    EmbeddingError,
    EmbeddingGateway,
    EmbeddingInput,
    EmbeddingModelIdentifier,
    EmbeddingProviderDisabled,
)
from .extraction import (
    DocumentExtractionService,
    EmptyExtractedTextError,
    ExtractionError,
    ExtractionRequest,
)


class IndexingRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_id: UUID
    request_id: str = Field(min_length=1, max_length=128)


class IndexingMetadata(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_id: UUID
    status: str
    chunk_count: int = Field(ge=0)
    embedded_count: int = Field(ge=0)
    embedding_model: str
    embedding_dimension: int = Field(gt=0)
    started_at: datetime
    completed_at: datetime
    request_id: str = Field(min_length=1, max_length=128)


class IndexingError(Exception):
    status_code = 500
    error_code = "INDEXING_FAILED"
    message = "The document could not be indexed."
    retryable = False


class IndexingDocumentNotFound(IndexingError):
    status_code = 404
    error_code = "INDEXING_DOCUMENT_NOT_FOUND"
    message = "The document was not found."


class IndexingOwnershipDenied(IndexingError):
    status_code = 404
    error_code = "INDEXING_DOCUMENT_NOT_FOUND"
    message = "The document was not found."


class IndexingStorageUnavailable(IndexingError):
    status_code = 503
    error_code = "INDEXING_STORAGE_UNAVAILABLE"
    message = "Document storage is unavailable."
    retryable = True


class IndexingStorageTimeout(IndexingError):
    status_code = 504
    error_code = "INDEXING_STORAGE_TIMEOUT"
    message = "Document storage timed out."
    retryable = True


class IndexingExtractionFailed(IndexingError):
    error_code = "INDEXING_EXTRACTION_FAILED"
    message = "Document text extraction failed."


class IndexingEmptyContent(IndexingError):
    error_code = "INDEXING_EMPTY_CONTENT"
    message = "The document contains no indexable text."


class IndexingChunkingFailed(IndexingError):
    error_code = "INDEXING_CHUNKING_FAILED"
    message = "Document chunking failed."


class IndexingEmbeddingUnavailable(IndexingError):
    status_code = 503
    error_code = "INDEXING_EMBEDDING_UNAVAILABLE"
    message = "The embedding provider is unavailable."
    retryable = True


class IndexingEmbeddingTimeout(IndexingError):
    status_code = 504
    error_code = "INDEXING_EMBEDDING_TIMEOUT"
    message = "The embedding provider timed out."
    retryable = True


class IndexingDimensionMismatch(IndexingError):
    error_code = "INDEXING_EMBEDDING_DIMENSION_MISMATCH"
    message = "The embedding dimension is incompatible with persistence."


class IndexingChunkPersistenceFailed(IndexingError):
    status_code = 503
    error_code = "INDEXING_CHUNK_PERSISTENCE_FAILED"
    message = "Document chunks could not be persisted."
    retryable = True


class IndexingAlreadyInProgress(IndexingError):
    status_code = 409
    error_code = "INDEXING_ALREADY_IN_PROGRESS"
    message = "Document indexing is already in progress."


class IndexingUnsupportedState(IndexingError):
    status_code = 409
    error_code = "INDEXING_UNSUPPORTED_STATE"
    message = "The document is not in an indexable state."


class DocumentIndexingService:
    """Synchronous, provider-neutral extraction-to-vector persistence pipeline."""

    def __init__(
        self,
        document_repository: DocumentRepository,
        storage: ObjectStorage,
        extractor: DocumentExtractionService,
        chunker: DocumentChunkingService,
        embedding_gateway: EmbeddingGateway,
        chunk_repository: DocumentChunkRepository,
        *,
        embedding_provider: str,
        embedding_model: str,
        embedding_dimension: int,
        embedding_max_input_chars: int,
        embedding_max_batch_size: int,
        max_input_bytes: int,
        max_output_chars: int,
    ) -> None:
        self._documents = document_repository
        self._storage = storage
        self._extractor = extractor
        self._chunker = chunker
        self._embeddings = embedding_gateway
        self._chunks = chunk_repository
        self._embedding_provider = embedding_provider
        self._embedding_model = embedding_model
        self._embedding_dimension = embedding_dimension
        self._embedding_max_input_chars = embedding_max_input_chars
        self._embedding_max_batch_size = embedding_max_batch_size
        self._max_input_bytes = max_input_bytes
        self._max_output_chars = max_output_chars

    def index(
        self,
        request: IndexingRequest,
        *,
        owner: DocumentOwner,
        access_token: str | None = None,
    ) -> IndexingMetadata:
        document = self._documents.get(
            request.document_id,
            owner=owner,
            access_token=access_token,
        )
        if document is None:
            raise IndexingDocumentNotFound()
        if document.owner.key() != owner.key():
            raise IndexingOwnershipDenied()
        if document.status is DocumentStatus.PROCESSING:
            raise IndexingAlreadyInProgress()
        if document.status is DocumentStatus.DELETED:
            raise IndexingUnsupportedState()

        started_at = datetime.now().astimezone()
        self._documents.update_status(
            document.id,
            owner=owner,
            status=DocumentStatus.PROCESSING,
            access_token=access_token,
        )
        try:
            if not document.storage_path:
                raise IndexingStorageUnavailable()
            content = self._storage.get(
                document.storage_path,
                owner=owner,
                access_token=access_token,
            )
            extracted = self._extractor.extract(
                ExtractionRequest(
                    document_id=document.id,
                    original_filename=document.original_filename,
                    content_type=document.content_type,
                    content=content,
                    max_input_bytes=self._max_input_bytes,
                    max_output_chars=self._max_output_chars,
                )
            )
            chunks = self._chunker.chunk_document(extracted, request_id=request.request_id)
            if not chunks:
                raise IndexingEmptyContent()
            embedded = self._embed_chunks(chunks, request.request_id)

            # Delete-before-rebuild is deterministic and prevents stale or duplicate rows.
            # A failed rebuild is marked failed and leaves no partial replacement rows.
            self._chunks.delete_for_document(
                document.id,
                owner=owner,
                access_token=access_token,
            )
            persisted = self._chunks.create_batch(
                chunks,
                owner=owner,
                access_token=access_token,
            )
            if len(persisted) != len(chunks):
                raise IndexingChunkPersistenceFailed()
            for record, vector in zip(persisted, embedded, strict=True):
                self._chunks.update_embedding(
                    record.id,
                    owner=owner,
                    model=self._embedding_model,
                    embedding=vector,
                    access_token=access_token,
                )
            completed_at = datetime.now().astimezone()
            self._documents.update_status(
                document.id,
                owner=owner,
                status=DocumentStatus.READY,
                access_token=access_token,
            )
            return IndexingMetadata(
                document_id=document.id,
                status=DocumentStatus.READY.value,
                chunk_count=len(chunks),
                embedded_count=len(embedded),
                embedding_model=self._embedding_model,
                embedding_dimension=self._embedding_dimension,
                started_at=started_at,
                completed_at=completed_at,
                request_id=request.request_id,
            )
        except IndexingError as error:
            self._fail(document.id, owner, access_token, error)
            raise
        except DocumentProviderTimeout:
            error = IndexingStorageTimeout()
            self._fail(document.id, owner, access_token, error)
            raise error
        except DocumentProviderUnavailable:
            error = IndexingStorageUnavailable()
            self._fail(document.id, owner, access_token, error)
            raise error
        except EmptyExtractedTextError:
            error = IndexingEmptyContent()
            self._fail(document.id, owner, access_token, error)
            raise error
        except ExtractionError:
            error = IndexingExtractionFailed()
            self._fail(document.id, owner, access_token, error)
            raise error
        except EmbeddingError as provider_error:
            error = self._map_embedding_error(provider_error)
            self._fail(document.id, owner, access_token, error)
            raise error
        except ChunkPersistenceError:
            error = IndexingChunkPersistenceFailed()
            self._cleanup_and_fail(document.id, owner, access_token, error)
            raise error
        except Exception:
            error = IndexingChunkPersistenceFailed()
            self._cleanup_and_fail(document.id, owner, access_token, error)
            raise error

    def _embed_chunks(self, chunks, request_id: str):
        model = EmbeddingModelIdentifier(
            provider=self._embedding_provider,
            model=self._embedding_model,
        )
        vectors = []
        for offset in range(0, len(chunks), self._embedding_max_batch_size):
            batch = chunks[offset : offset + self._embedding_max_batch_size]
            response = self._embeddings.embed_batch(
                BatchEmbeddingRequest(
                    model=model,
                    inputs=[
                        EmbeddingInput(input_id=item.metadata.chunk_id, text=item.content)
                        for item in batch
                    ],
                    dimension=self._embedding_dimension,
                    max_input_chars=self._embedding_max_input_chars,
                    max_batch_size=self._embedding_max_batch_size,
                ),
                request_id=request_id,
            )
            by_id = {item.input_id: item.vector for item in response.embeddings}
            if len(by_id) != len(batch) or any(item.metadata.chunk_id not in by_id for item in batch):
                raise IndexingDimensionMismatch()
            for item in batch:
                vector = by_id[item.metadata.chunk_id]
                if vector.dimension != self._embedding_dimension:
                    raise IndexingDimensionMismatch()
                vectors.append(vector)
        return vectors

    @staticmethod
    def _map_embedding_error(error: EmbeddingError) -> IndexingError:
        code = getattr(error, "error_code", "")
        if code == "EMBEDDING_PROVIDER_TIMEOUT":
            return IndexingEmbeddingTimeout()
        if code == "EMBEDDING_DIMENSION_MISMATCH":
            return IndexingDimensionMismatch()
        if isinstance(error, EmbeddingProviderDisabled) or "UNAVAILABLE" in code:
            return IndexingEmbeddingUnavailable()
        return IndexingEmbeddingUnavailable()

    def _cleanup_and_fail(
        self,
        document_id: UUID,
        owner: DocumentOwner,
        access_token: str | None,
        error: IndexingError,
    ) -> None:
        try:
            self._chunks.delete_for_document(
                document_id,
                owner=owner,
                access_token=access_token,
            )
        except Exception:
            pass
        self._fail(document_id, owner, access_token, error)

    def _fail(
        self,
        document_id: UUID,
        owner: DocumentOwner,
        access_token: str | None,
        error: IndexingError,
    ) -> None:
        try:
            self._documents.update_status(
                document_id,
                owner=owner,
                status=DocumentStatus.FAILED,
                error_code=error.error_code,
                error_message=error.message,
                access_token=access_token,
            )
        except Exception:
            pass
