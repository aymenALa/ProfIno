from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from datetime import datetime, timezone
from typing import Any
from uuid import UUID, uuid4

import httpx

from packages.domain.chunking import DocumentChunk
from packages.domain.document import DocumentOwner
from packages.domain.document_chunks import (
    ChunkDimensionMismatch,
    ChunkNotFound,
    ChunkOwnerMismatch,
    ChunkPersistenceError,
    ChunkProviderTimeout,
    ChunkProviderUnavailable,
    DocumentChunkRecord,
    DocumentChunkRepository,
)
from packages.domain.embedding import EmbeddingVector


UTC = timezone.utc
ChunkClientBuilder = Callable[[str], Any]
_CHUNK_COLUMNS = (
    "id,document_id,owner_id,chunk_key,ordinal,content,content_hash,page_number,section_heading,"
    "start_offset,end_offset,source_format,embedding_model,embedding_dimension,embedding,metadata,"
    "created_at,updated_at"
)


def vector_literal(values: Sequence[float]) -> str:
    """Serialize a vector using pgvector's text input format for PostgREST."""

    return "[" + ",".join(format(value, ".17g") for value in values) + "]"


def _safe_provider_error(error: Exception) -> ChunkPersistenceError:
    if isinstance(error, (httpx.TimeoutException, TimeoutError)) or "timeout" in type(error).__name__.lower():
        return ChunkProviderTimeout()
    return ChunkProviderUnavailable()


def _build_supabase_chunk_client(settings: Any, access_token: str) -> Any:
    from supabase import create_client
    from supabase.lib.client_options import SyncClientOptions

    if not settings.supabase_url or not settings.supabase_publishable_key:
        raise ChunkProviderUnavailable()
    timeout = settings.supabase_auth_timeout_seconds
    http_client = httpx.Client(
        timeout=httpx.Timeout(timeout),
        follow_redirects=True,
        http2=True,
    )
    return create_client(
        settings.supabase_url,
        settings.supabase_publishable_key.get_secret_value(),
        options=SyncClientOptions(
            auto_refresh_token=False,
            persist_session=False,
            headers={"Authorization": f"Bearer {access_token}"},
            postgrest_client_timeout=timeout,
            storage_client_timeout=int(timeout),
            function_client_timeout=int(timeout),
            httpx_client=http_client,
        ),
    )


def _response_data(response: Any) -> Any:
    data = getattr(response, "data", None)
    if data is None and isinstance(response, Mapping):
        data = response.get("data")
    return data


def _rows(response: Any) -> list[Mapping[str, Any]]:
    data = _response_data(response)
    if data is None:
        return []
    if not isinstance(data, list) or any(not isinstance(row, Mapping) for row in data):
        raise ChunkProviderUnavailable()
    return list(data)


def _one_row(response: Any) -> Mapping[str, Any] | None:
    data = _response_data(response)
    if isinstance(data, Mapping):
        return data
    rows = _rows(response)
    return rows[0] if rows else None


def _embedding_values(value: Any) -> list[float] | None:
    if value is None:
        return None
    if isinstance(value, str):
        text = value.strip()
        if not (text.startswith("[") and text.endswith("]")):
            raise ChunkProviderUnavailable()
        text = text[1:-1].strip()
        return [] if not text else [float(item.strip()) for item in text.split(",")]
    if isinstance(value, Sequence) and not isinstance(value, (bytes, bytearray, str)):
        return [float(item) for item in value]
    raise ChunkProviderUnavailable()


def _record(row: Mapping[str, Any], owner: DocumentOwner, *, dimension: int) -> DocumentChunkRecord:
    try:
        vector_values = _embedding_values(row.get("embedding"))
        vector = (
            EmbeddingVector(values=[float(value) for value in vector_values], dimension=dimension)
            if vector_values is not None
            else None
        )
        return DocumentChunkRecord(
            id=UUID(str(row["id"])),
            owner=owner,
            chunk=DocumentChunk(
                content=str(row["content"]),
                metadata={
                    "document_id": UUID(str(row["document_id"])),
                    "chunk_id": str(row["chunk_key"]),
                    "ordinal": int(row["ordinal"]),
                    "page_number": row.get("page_number"),
                    "section": row.get("section_heading"),
                    "start_char": int(row.get("start_offset") or 0),
                    "end_char": int(row.get("end_offset") or len(str(row["content"]))),
                    "source_format": row.get("source_format") or "text",
                    "character_count": len(str(row["content"])),
                    "content_sha256": str(row["content_hash"]),
                },
            ),
            embedding_model=row.get("embedding_model"),
            embedding=vector,
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )
    except Exception:
        raise ChunkProviderUnavailable() from None


class InMemoryDocumentChunkRepository(DocumentChunkRepository):
    def __init__(self, *, embedding_dimension: int = 32) -> None:
        self._embedding_dimension = embedding_dimension
        self._records: dict[tuple[tuple[str, UUID, UUID | None], UUID], DocumentChunkRecord] = {}
        self._document_owners: dict[UUID, tuple[str, UUID, UUID | None]] = {}

    def create(
        self,
        chunk: DocumentChunk,
        *,
        owner: DocumentOwner,
        access_token: str | None = None,
        embedding_model: str | None = None,
        embedding: EmbeddingVector | None = None,
    ) -> DocumentChunkRecord:
        self._validate_owner(chunk.metadata.document_id, owner)
        self._validate_embedding(embedding, embedding_model=embedding_model)
        record = DocumentChunkRecord(
            id=uuid4(),
            owner=owner,
            chunk=chunk,
            embedding_model=embedding_model,
            embedding=embedding,
            created_at=datetime.now(UTC),
            updated_at=datetime.now(UTC),
        )
        self._records[(owner.key(), record.id)] = record
        return record

    def create_batch(
        self,
        chunks: Sequence[DocumentChunk],
        *,
        owner: DocumentOwner,
        access_token: str | None = None,
    ) -> list[DocumentChunkRecord]:
        for chunk in chunks:
            self._validate_owner(chunk.metadata.document_id, owner)
        return [self.create(chunk, owner=owner) for chunk in chunks]

    def list_for_document(
        self,
        document_id: UUID,
        *,
        owner: DocumentOwner,
        access_token: str | None = None,
    ) -> list[DocumentChunkRecord]:
        return sorted(
            (
                record
                for record in self._records.values()
                if record.owner.key() == owner.key() and record.chunk.metadata.document_id == document_id
            ),
            key=lambda record: record.chunk.metadata.ordinal,
        )

    def delete_for_document(
        self,
        document_id: UUID,
        *,
        owner: DocumentOwner,
        access_token: str | None = None,
    ) -> int:
        keys = [
            key
            for key, record in self._records.items()
            if record.owner.key() == owner.key() and record.chunk.metadata.document_id == document_id
        ]
        for key in keys:
            del self._records[key]
        return len(keys)

    def update_embedding(
        self,
        chunk_id: UUID,
        *,
        owner: DocumentOwner,
        model: str,
        embedding: EmbeddingVector,
        access_token: str | None = None,
    ) -> DocumentChunkRecord:
        self._validate_embedding(embedding, embedding_model=model)
        key = (owner.key(), chunk_id)
        record = self._records.get(key)
        if record is None:
            raise ChunkNotFound()
        updated = record.model_copy(
            update={
                "embedding_model": model,
                "embedding": embedding,
                "updated_at": datetime.now(UTC),
            }
        )
        self._records[key] = updated
        return updated

    def list_by_owner(
        self,
        *,
        owner: DocumentOwner,
        access_token: str | None = None,
    ) -> list[DocumentChunkRecord]:
        return sorted(
            (record for record in self._records.values() if record.owner.key() == owner.key()),
            key=lambda record: (record.chunk.metadata.document_id, record.chunk.metadata.ordinal),
        )

    def _validate_owner(self, document_id: UUID, owner: DocumentOwner) -> None:
        owner_key = owner.key()
        existing = self._document_owners.get(document_id)
        if existing is not None and existing != owner_key:
            raise ChunkOwnerMismatch()
        self._document_owners[document_id] = owner_key

    def _validate_embedding(
        self, embedding: EmbeddingVector | None, *, embedding_model: str | None = None
    ) -> None:
        if embedding is None and embedding_model is not None:
            raise ChunkValidationError()
        if embedding is not None and embedding.dimension != self._embedding_dimension:
            raise ChunkDimensionMismatch()


class SupabaseDocumentChunkRepository(DocumentChunkRepository):
    """Caller-scoped chunk persistence; RLS remains the ownership authority."""

    def __init__(
        self,
        settings: Any,
        *,
        client_builder: ChunkClientBuilder | None = None,
    ) -> None:
        self._settings = settings
        self._embedding_dimension = settings.embedding_dimension
        self._client_builder = client_builder or (
            lambda token: _build_supabase_chunk_client(settings, token)
        )

    def _client(self, access_token: str | None) -> Any:
        if not access_token:
            raise ChunkProviderUnavailable()
        try:
            return self._client_builder(access_token)
        except ChunkPersistenceError:
            raise
        except Exception as error:
            raise _safe_provider_error(error) from None

    def create(
        self,
        chunk: DocumentChunk,
        *,
        owner: DocumentOwner,
        access_token: str | None = None,
        embedding_model: str | None = None,
        embedding: EmbeddingVector | None = None,
    ) -> DocumentChunkRecord:
        self._validate_embedding(embedding)
        client = self._client(access_token)
        payload = self._payload(chunk, owner, embedding_model=embedding_model, embedding=embedding)
        try:
            response = (
                client.table("document_chunks")
                .insert(payload)
                .select(_CHUNK_COLUMNS)
                .single()
                .execute()
            )
            row = _one_row(response)
            if row is None:
                raise ChunkProviderUnavailable()
            return _record(row, owner, dimension=self._embedding_dimension)
        except ChunkPersistenceError:
            raise
        except Exception as error:
            raise _safe_provider_error(error) from None

    def create_batch(
        self,
        chunks: Sequence[DocumentChunk],
        *,
        owner: DocumentOwner,
        access_token: str | None = None,
    ) -> list[DocumentChunkRecord]:
        client = self._client(access_token)
        payload = [self._payload(chunk, owner) for chunk in chunks]
        try:
            rows = _rows(
                client.table("document_chunks")
                .insert(payload)
                .select(_CHUNK_COLUMNS)
                .execute()
            )
            records = [_record(row, owner, dimension=self._embedding_dimension) for row in rows]
            return sorted(records, key=lambda record: record.chunk.metadata.ordinal)
        except ChunkPersistenceError:
            raise
        except Exception as error:
            raise _safe_provider_error(error) from None

    def list_for_document(
        self,
        document_id: UUID,
        *,
        owner: DocumentOwner,
        access_token: str | None = None,
    ) -> list[DocumentChunkRecord]:
        return self._list("document_id", document_id, owner=owner, access_token=access_token)

    def delete_for_document(
        self,
        document_id: UUID,
        *,
        owner: DocumentOwner,
        access_token: str | None = None,
    ) -> int:
        client = self._client(access_token)
        try:
            response = (
                client.table("document_chunks")
                .delete()
                .eq("document_id", str(document_id))
                .eq("owner_id", str(owner.principal_id))
                .select("id")
                .execute()
            )
            return len(_rows(response))
        except ChunkPersistenceError:
            raise
        except Exception as error:
            raise _safe_provider_error(error) from None

    def update_embedding(
        self,
        chunk_id: UUID,
        *,
        owner: DocumentOwner,
        model: str,
        embedding: EmbeddingVector,
        access_token: str | None = None,
    ) -> DocumentChunkRecord:
        self._validate_embedding(embedding)
        client = self._client(access_token)
        try:
            response = (
                client.table("document_chunks")
                .update(
                    {
                        "embedding_model": model,
                        "embedding_dimension": embedding.dimension,
                        "embedding": vector_literal(embedding.values),
                    }
                )
                .eq("id", str(chunk_id))
                .eq("owner_id", str(owner.principal_id))
                .select(_CHUNK_COLUMNS)
                .single()
                .execute()
            )
            row = _one_row(response)
            if row is None:
                raise ChunkNotFound()
            return _record(row, owner, dimension=self._embedding_dimension)
        except ChunkPersistenceError:
            raise
        except Exception as error:
            raise _safe_provider_error(error) from None

    def list_by_owner(
        self,
        *,
        owner: DocumentOwner,
        access_token: str | None = None,
    ) -> list[DocumentChunkRecord]:
        return self._list("owner_id", owner.principal_id, owner=owner, access_token=access_token)

    def _list(
        self,
        column: str,
        value: object,
        *,
        owner: DocumentOwner,
        access_token: str | None,
    ) -> list[DocumentChunkRecord]:
        client = self._client(access_token)
        try:
            query = client.table("document_chunks").select(_CHUNK_COLUMNS).eq(column, str(value))
            if column != "owner_id":
                query = query.eq("owner_id", str(owner.principal_id))
            rows = _rows(query.order("ordinal").execute())
            return sorted(
                (_record(row, owner, dimension=self._embedding_dimension) for row in rows),
                key=lambda record: (record.chunk.metadata.document_id, record.chunk.metadata.ordinal),
            )
        except ChunkPersistenceError:
            raise
        except Exception as error:
            raise _safe_provider_error(error) from None

    def _validate_embedding(self, embedding: EmbeddingVector | None) -> None:
        if embedding is not None and embedding.dimension != self._embedding_dimension:
            raise ChunkDimensionMismatch()

    @staticmethod
    def _payload(
        chunk: DocumentChunk,
        owner: DocumentOwner,
        *,
        embedding_model: str | None = None,
        embedding: EmbeddingVector | None = None,
    ) -> dict[str, Any]:
        metadata = chunk.metadata
        return {
            "document_id": str(metadata.document_id),
            "owner_id": str(owner.principal_id),
            "chunk_key": metadata.chunk_id,
            "ordinal": metadata.ordinal,
            "content": chunk.content,
            "content_hash": metadata.content_sha256,
            "page_number": metadata.page_number,
            "section_heading": metadata.section,
            "start_offset": metadata.start_char,
            "end_offset": metadata.end_char,
            "source_format": metadata.source_format,
            "embedding_model": embedding_model,
            "embedding_dimension": embedding.dimension if embedding else None,
            "embedding": embedding.values if embedding else None,
            "metadata": {},
        }


def create_document_chunk_repository(settings: Any) -> DocumentChunkRepository:
    backend = getattr(
        getattr(settings, "document_persistence_backend", "memory"),
        "value",
        settings.document_persistence_backend,
    )
    if backend == "memory":
        return InMemoryDocumentChunkRepository(embedding_dimension=settings.embedding_dimension)
    if backend == "supabase":
        return SupabaseDocumentChunkRepository(settings)
    raise ChunkProviderUnavailable()
