from __future__ import annotations

from uuid import UUID

from packages.db.document_chunk_repository import InMemoryDocumentChunkRepository
from packages.domain.chunking import ChunkMetadata, DocumentChunk
from packages.domain.document import DocumentOwner
from packages.domain.embedding import EmbeddingVector
from packages.domain.retrieval import InMemoryHybridRetriever, RetrievalRequest, RetrievalSearchMode


def test_indexed_chunks_flow_into_owner_scoped_hybrid_retrieval() -> None:
    owner = DocumentOwner(principal_type="authenticated", principal_id=UUID("11111111-1111-4111-8111-111111111111"))
    other = DocumentOwner(principal_type="authenticated", principal_id=UUID("22222222-2222-4222-8222-222222222222"))
    document_id = UUID("33333333-3333-4333-8333-333333333333")
    repository = InMemoryDocumentChunkRepository(embedding_dimension=32)
    chunk = DocumentChunk(
        content="hybrid retrieval ownership",
        metadata=ChunkMetadata(
            document_id=document_id,
            chunk_id="chunk-0",
            ordinal=0,
            source_format="text",
            character_count=28,
            content_sha256="a" * 64,
            start_char=0,
            end_char=28,
        ),
    )
    repository.create(
        chunk,
        owner=owner,
        embedding_model="deterministic-v1",
        embedding=EmbeddingVector(values=[1.0] + [0.0] * 31, dimension=32),
    )
    retriever = InMemoryHybridRetriever(repository)

    response = retriever.retrieve(
        RetrievalRequest(query="hybrid ownership", mode=RetrievalSearchMode.HYBRID),
        owner=owner,
        query_vector=EmbeddingVector(values=[1.0] + [0.0] * 31, dimension=32),
    )

    assert len(response.results) == 1
    assert response.results[0].provenance.document_id == document_id
    assert retriever.retrieve(
        RetrievalRequest(query="hybrid ownership", mode=RetrievalSearchMode.KEYWORD), owner=other
    ).results == []
