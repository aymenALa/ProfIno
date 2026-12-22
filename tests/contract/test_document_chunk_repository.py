from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID

import pytest

from packages.db.document_chunk_repository import (
    InMemoryDocumentChunkRepository,
    SupabaseDocumentChunkRepository,
    _one_row,
    vector_literal,
)
from packages.domain.chunking import ChunkMetadata, DocumentChunk
from packages.domain.document import DocumentOwner
from packages.domain.document_chunks import ChunkDimensionMismatch, ChunkOwnerMismatch
from packages.domain.embedding import EmbeddingVector


OWNER = DocumentOwner(
    principal_type="authenticated",
    principal_id=UUID("11111111-1111-4111-8111-111111111111"),
)
OTHER_OWNER = DocumentOwner(
    principal_type="authenticated",
    principal_id=UUID("22222222-2222-4222-8222-222222222222"),
)
DOCUMENT_ID = UUID("33333333-3333-4333-8333-333333333333")


def test_vector_literal_uses_pgvector_text_format() -> None:
    assert vector_literal([0.0, 0.125, -1.0]) == "[0,0.125,-1]"


def test_single_postgrest_response_mapping_is_accepted() -> None:
    class Response:
        data = {"id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"}

    assert _one_row(Response())["id"] == "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"


def test_supabase_vector_response_literal_is_parsed() -> None:
    calls: list[object] = []

    class Response:
        data = [{
            "id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
            "document_id": str(DOCUMENT_ID),
            "owner_id": str(OWNER.principal_id),
            "chunk_key": "chunk-0",
            "ordinal": 0,
            "content": "chunk content",
            "content_hash": "a" * 64,
            "page_number": 1,
            "section_heading": "Notes",
            "start_offset": 0,
            "end_offset": 13,
            "source_format": "text",
            "embedding_model": "deterministic-v1",
            "embedding_dimension": 32,
            "embedding": "[" + ",".join(["0"] * 32) + "]",
            "metadata": {},
            "created_at": datetime.now(timezone.utc),
            "updated_at": datetime.now(timezone.utc),
        }]

    class Query:
        def update(self, payload):
            calls.append(("update", payload))
            return self

        def eq(self, *_args):
            return self

        def select(self, _columns):
            return self

        def single(self):
            return self

        def execute(self):
            return Response()

    class Client:
        def table(self, _name):
            return Query()

    settings = type("Settings", (), {"embedding_dimension": 32})()
    repository = SupabaseDocumentChunkRepository(
        settings,
        client_builder=lambda _token: Client(),
    )

    result = repository.update_embedding(
        UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"),
        owner=OWNER,
        model="deterministic-v1",
        embedding=EmbeddingVector(values=[0.0] * 32, dimension=32),
        access_token="caller-token",
    )

    assert result.embedding is not None
    assert result.embedding.dimension == 32
    payload = next(value for kind, value in calls if kind == "update")
    assert isinstance(payload["embedding"], str)


def chunk(ordinal: int, content: str = "chunk content") -> DocumentChunk:
    return DocumentChunk(
        content=content,
        metadata=ChunkMetadata(
            document_id=DOCUMENT_ID,
            chunk_id=f"chunk-{ordinal}",
            ordinal=ordinal,
            page_number=1,
            section="Notes",
            start_char=ordinal,
            end_char=ordinal + len(content),
            source_format="text",
            character_count=len(content),
            content_sha256=("a" * 64),
        ),
    )


def test_memory_repository_is_ordered_and_isolates_owners() -> None:
    repository = InMemoryDocumentChunkRepository(embedding_dimension=32)
    repository.create_batch([chunk(2), chunk(0), chunk(1)], owner=OWNER)

    records = repository.list_for_document(DOCUMENT_ID, owner=OWNER)
    assert [record.chunk.metadata.ordinal for record in records] == [0, 1, 2]
    assert repository.list_for_document(DOCUMENT_ID, owner=OTHER_OWNER) == []
    assert len(repository.list_by_owner(owner=OWNER)) == 3
    assert repository.delete_for_document(DOCUMENT_ID, owner=OTHER_OWNER) == 0
    assert repository.delete_for_document(DOCUMENT_ID, owner=OWNER) == 3


def test_memory_repository_validates_fixed_dimension_and_document_owner() -> None:
    repository = InMemoryDocumentChunkRepository(embedding_dimension=32)
    vector = EmbeddingVector(values=[0.1] * 32, dimension=32)
    repository.create(chunk(0), owner=OWNER, embedding_model="deterministic-v1", embedding=vector)

    with pytest.raises(ChunkDimensionMismatch):
        repository.update_embedding(
            UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"),
            owner=OWNER,
            model="deterministic-v1",
            embedding=EmbeddingVector(values=[0.1] * 8, dimension=8),
        )

    with pytest.raises(ChunkOwnerMismatch):
        repository.create(chunk(1), owner=OTHER_OWNER)


def test_supabase_repository_uses_caller_token_and_server_owner_context() -> None:
    calls: list[object] = []

    class Response:
        data = [{
            "id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
            "document_id": str(DOCUMENT_ID),
            "owner_id": str(OWNER.principal_id),
            "chunk_key": "chunk-0",
            "ordinal": 0,
            "content": "chunk content",
            "content_hash": "a" * 64,
            "page_number": 1,
            "section_heading": "Notes",
            "start_offset": 0,
            "end_offset": 13,
            "source_format": "text",
            "embedding_model": None,
            "embedding_dimension": None,
            "embedding": None,
            "metadata": {},
            "created_at": datetime.now(timezone.utc),
            "updated_at": datetime.now(timezone.utc),
        }]

    class Query:
        def insert(self, payload):
            calls.append(("insert", payload))
            return self

        def select(self, columns):
            return self

        def single(self):
            return self

        def execute(self):
            return Response()

    class Client:
        def table(self, name):
            calls.append(("table", name))
            return Query()

    settings = type(
        "Settings",
        (),
        {
            "embedding_dimension": 32,
            "supabase_url": "https://example.supabase.co",
            "supabase_publishable_key": None,
            "supabase_auth_timeout_seconds": 10.0,
        },
    )()
    repository = SupabaseDocumentChunkRepository(
        settings,
        client_builder=lambda token: (calls.append(("token", token)) or Client()),
    )
    result = repository.create(chunk(0), owner=OWNER, access_token="caller-token")

    assert result.owner == OWNER
    assert ("token", "caller-token") in calls
    insert_payload = next(value for kind, value in calls if kind == "insert")
    assert insert_payload["owner_id"] == str(OWNER.principal_id)
    assert "access_token" not in str(insert_payload)
    assert "service_role" not in str(insert_payload)
