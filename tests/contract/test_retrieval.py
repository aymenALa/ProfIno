from __future__ import annotations

from uuid import UUID

import pytest

from packages.db.document_chunk_repository import InMemoryDocumentChunkRepository
from packages.db.retrieval_repository import SupabaseRetrievalRepository
from packages.domain.chunking import ChunkMetadata, DocumentChunk
from packages.domain.document import DocumentOwner
from packages.domain.embedding import EmbeddingVector
from packages.domain.retrieval import (
    HybridRetrievalResponse,
    InMemoryHybridRetriever,
    RetrievalInvalidRequest,
    RetrievalProviderTimeout,
    RetrievalProviderUnavailable,
    RetrievalRequest,
    RetrievalSearchMode,
    normalize_keyword_query,
)


OWNER = DocumentOwner(principal_type="authenticated", principal_id=UUID("11111111-1111-4111-8111-111111111111"))
OTHER = DocumentOwner(principal_type="authenticated", principal_id=UUID("22222222-2222-4222-8222-222222222222"))
DOC_A = UUID("33333333-3333-4333-8333-333333333333")
DOC_B = UUID("44444444-4444-4444-8444-444444444444")
DOC_C = UUID("55555555-5555-4555-8555-555555555555")


def make_chunk(document_id: UUID, ordinal: int, content: str) -> DocumentChunk:
    return DocumentChunk(
        content=content,
        metadata=ChunkMetadata(
            document_id=document_id,
            chunk_id=f"chunk-{ordinal}",
            ordinal=ordinal,
            page_number=1,
            section="Notes",
            start_char=ordinal,
            end_char=ordinal + len(content),
            source_format="text",
            character_count=len(content),
            content_sha256=(f"{ordinal:064x}"),
        ),
    )


def vector(index: int) -> EmbeddingVector:
    values = [0.0] * 32
    values[index] = 1.0
    return EmbeddingVector(values=values, dimension=32)


def seeded_repository() -> InMemoryDocumentChunkRepository:
    repository = InMemoryDocumentChunkRepository(embedding_dimension=32)
    repository.create(make_chunk(DOC_A, 0, "Python security and ownership"), owner=OWNER, embedding_model="fake", embedding=vector(0))
    repository.create(make_chunk(DOC_A, 1, "Python deployment notes"), owner=OWNER, embedding_model="fake", embedding=vector(1))
    repository.create(make_chunk(DOC_B, 0, "Unrelated astronomy"), owner=OWNER, embedding_model="fake", embedding=vector(2))
    repository.create(make_chunk(DOC_C, 0, "private other owner"), owner=OTHER, embedding_model="fake", embedding=vector(0))
    return repository


def test_keyword_retrieval_is_owner_scoped_and_has_provenance() -> None:
    retriever = InMemoryHybridRetriever(seeded_repository())
    request = RetrievalRequest(query="Python security", mode=RetrievalSearchMode.KEYWORD, top_k=5)

    response = retriever.retrieve(request, owner=OWNER)

    assert len(response.results) == 2
    assert response.results[0].provenance.document_id == DOC_A
    assert all(result.provenance.document_id != DOC_B or result.final_score == 0 for result in response.results)
    assert all(result.provenance.document_id != DOC_C for result in response.results)
    assert response.diagnostics.keyword_count == 2


@pytest.mark.parametrize("query", ["PYTHON, SECURITY!", "Which Python security?", "security?"])
def test_keyword_retrieval_is_case_and_punctuation_tolerant_for_short_questions(query: str) -> None:
    retriever = InMemoryHybridRetriever(seeded_repository())

    response = retriever.retrieve(
        RetrievalRequest(query=query, mode=RetrievalSearchMode.KEYWORD, top_k=5), owner=OWNER
    )

    assert response.results
    assert response.results[0].provenance.document_id == DOC_A


def test_natural_language_keyword_retrieval_ignores_stopwords_and_normalizes_plurals() -> None:
    repository = InMemoryDocumentChunkRepository(embedding_dimension=32)
    repository.create(
        make_chunk(DOC_A, 0, "The operating identifier is cobalt-otter."),
        owner=OWNER,
    )
    retriever = InMemoryHybridRetriever(repository)

    response = retriever.retrieve(
        RetrievalRequest(
            query="What does the document say about its operating identifiers?",
            mode=RetrievalSearchMode.KEYWORD,
        ),
        owner=OWNER,
    )

    assert [result.provenance.document_id for result in response.results] == [DOC_A]


def test_keyword_query_normalization_is_deterministic_and_operator_safe() -> None:
    assert normalize_keyword_query("What does IDENTIFIERS say about it?") == (
        "identifiers OR identifier OR say"
    )
    assert "&" not in normalize_keyword_query("a && secret")


def test_empty_keyword_query_does_not_call_supabase_or_fabricate_results() -> None:
    calls: list[object] = []

    class Client:
        def rpc(self, *_args):
            calls.append(True)
            raise AssertionError("empty normalized queries must not call the provider")

    settings = type("Settings", (), {"embedding_dimension": 32})()
    repository = SupabaseRetrievalRepository(settings, client_builder=lambda _token: Client())

    assert repository.keyword_search(
        RetrievalRequest(query="the and what", mode=RetrievalSearchMode.KEYWORD),
        owner=OWNER,
        access_token="caller-token",
    ) == []
    assert calls == []


def test_supabase_keyword_search_forwards_normalized_query_owner_filters_and_token() -> None:
    calls: list[tuple[str, dict[str, object], str]] = []

    class Response:
        data = []

    class Rpc:
        def execute(self):
            return Response()

    class Client:
        def rpc(self, name, params):
            calls.append((name, params, "caller-token"))
            return Rpc()

    settings = type("Settings", (), {"embedding_dimension": 32})()
    repository = SupabaseRetrievalRepository(settings, client_builder=lambda token: Client())

    assert repository.keyword_search(
        RetrievalRequest(
            query="What does the document say about its operating identifiers?",
            mode=RetrievalSearchMode.KEYWORD,
            filters={"document_ids": [DOC_A]},
        ),
        owner=OWNER,
        access_token="caller-token",
    ) == []
    assert calls[0][0] == "search_document_chunks_keyword"
    assert calls[0][1]["query_text"] == (
        "document OR say OR operating OR identifiers OR identifier"
    )
    assert calls[0][1]["match_owner_id"] == str(OWNER.principal_id)
    assert calls[0][1]["match_document_ids"] == [str(DOC_A)]
    assert calls[0][2] == "caller-token"


def test_hybrid_keeps_keyword_results_when_vector_results_are_empty() -> None:
    repository = InMemoryDocumentChunkRepository(embedding_dimension=32)
    repository.create(make_chunk(DOC_A, 0, "rare retrieval anchor"), owner=OWNER)
    retriever = InMemoryHybridRetriever(repository)

    response = retriever.retrieve(
        RetrievalRequest(query="rare anchor", mode=RetrievalSearchMode.HYBRID),
        owner=OWNER,
        query_vector=vector(0),
    )

    assert response.diagnostics.keyword_count == 1
    assert response.diagnostics.vector_count == 0
    assert [result.provenance.document_id for result in response.results] == [DOC_A]


def test_hybrid_does_not_drop_keyword_match_because_of_a_low_confidence_vector_match() -> None:
    repository = InMemoryDocumentChunkRepository(embedding_dimension=32)
    repository.create(make_chunk(DOC_A, 0, "rare retrieval anchor"), owner=OWNER)
    repository.create(make_chunk(DOC_B, 0, "unrelated vector material"), owner=OWNER, embedding_model="fake", embedding=vector(1))
    retriever = InMemoryHybridRetriever(repository)

    response = retriever.retrieve(
        RetrievalRequest(query="rare anchor", mode=RetrievalSearchMode.HYBRID),
        owner=OWNER,
        query_vector=vector(1),
    )

    assert DOC_A in [result.provenance.document_id for result in response.results]


def test_vector_and_hybrid_retrieval_are_deterministic_and_deduplicated() -> None:
    retriever = InMemoryHybridRetriever(seeded_repository())
    request = RetrievalRequest(query="Python", mode=RetrievalSearchMode.HYBRID, top_k=2)

    response = retriever.retrieve(request, owner=OWNER, query_vector=vector(0))

    assert len(response.results) == 2
    assert len({result.provenance.chunk_id for result in response.results}) == 2
    assert response.results[0].provenance.ordinal == 0
    assert response.results[0].keyword_score is not None
    assert response.results[0].vector_score is not None
    assert response.results[0].final_score >= response.results[1].final_score


def test_document_filter_and_validation_are_bounded() -> None:
    retriever = InMemoryHybridRetriever(seeded_repository())
    request = RetrievalRequest(query="Python", mode=RetrievalSearchMode.KEYWORD, filters={"document_ids": [DOC_B]})
    response = retriever.retrieve(request, owner=OWNER)
    assert [result.provenance.document_id for result in response.results] == []

    with pytest.raises(ValueError):
        RetrievalRequest(query=" ")
    with pytest.raises(ValueError):
        RetrievalRequest(query="x", top_k=51)
    with pytest.raises(ValueError):
        RetrievalRequest(query="x", mode=RetrievalSearchMode.VECTOR, vector_weight=0)
    with pytest.raises(RetrievalInvalidRequest):
        retriever.retrieve(RetrievalRequest(query="x", mode=RetrievalSearchMode.VECTOR), owner=OWNER)


def test_supabase_adapter_uses_caller_scoped_rpc_without_secret_material() -> None:
    calls: list[object] = []

    class Response:
        data = [{
            "id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
            "document_id": str(DOC_A),
            "chunk_key": "chunk-0",
            "ordinal": 0,
            "content": "Python security",
            "content_hash": "0" * 64,
            "page_number": 1,
            "section_heading": "Notes",
            "start_offset": 0,
            "end_offset": 15,
            "source_format": "text",
            "similarity": 0.9,
        }]

    class Rpc:
        def execute(self):
            return Response()

    class Client:
        def rpc(self, name, params):
            calls.append((name, params))
            return Rpc()

    settings = type("Settings", (), {"embedding_dimension": 32})()
    repository = SupabaseRetrievalRepository(settings, client_builder=lambda token: Client())
    result = repository.vector_search(
        RetrievalRequest(query="Python", mode=RetrievalSearchMode.VECTOR),
        owner=OWNER,
        query_vector=vector(0),
        access_token="caller-token",
    )

    assert result[0].vector_score == 0.9
    assert calls[0][0] == "match_document_chunks"
    assert calls[0][1]["match_owner_id"] == str(OWNER.principal_id)
    assert "caller-token" not in str(result)


def test_supabase_retrieve_returns_fused_caller_scoped_hybrid_response() -> None:
    calls: list[tuple[str, str, dict[str, object]]] = []

    keyword_row = {
        "id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
        "document_id": str(DOC_A),
        "chunk_key": "chunk-0",
        "ordinal": 0,
        "content": "Python security",
        "content_hash": "0" * 64,
        "page_number": 1,
        "section_heading": "Notes",
        "start_offset": 0,
        "end_offset": 15,
        "source_format": "text",
        "keyword_score": 0.8,
    }
    vector_row = {**keyword_row, "similarity": 0.6}
    vector_only_row = {
        "id": "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb",
        "document_id": str(DOC_B),
        "chunk_key": "chunk-0",
        "ordinal": 0,
        "content": "Vector only",
        "content_hash": "1" * 64,
        "page_number": 1,
        "section_heading": "Notes",
        "start_offset": 0,
        "end_offset": 11,
        "source_format": "text",
        "similarity": 0.5,
    }

    class Response:
        def __init__(self, data):
            self.data = data

    class Rpc:
        def __init__(self, data):
            self._data = data

        def execute(self):
            return Response(self._data)

    def make_client(token: str):
        class Client:
            def rpc(self, name, params):
                calls.append((token, name, params))
                if name == "search_document_chunks_keyword":
                    return Rpc([keyword_row])
                return Rpc([vector_row, vector_only_row])

        return Client()

    settings = type("Settings", (), {"embedding_dimension": 32})()
    repository = SupabaseRetrievalRepository(settings, client_builder=make_client)

    response = repository.retrieve(
        RetrievalRequest(
            query="Python security",
            mode=RetrievalSearchMode.HYBRID,
            filters={"document_ids": [DOC_A, DOC_B]},
            top_k=5,
            min_score=0.2,
            request_id="req-hybrid-1",
        ),
        owner=OWNER,
        query_vector=vector(0),
        access_token="caller-secret-token",
    )

    assert isinstance(response, HybridRetrievalResponse)
    assert response.diagnostics.request_id == "req-hybrid-1"
    assert response.diagnostics.keyword_count == 1
    assert response.diagnostics.vector_count == 2
    assert response.diagnostics.fused_count == 2
    assert len({item.provenance.chunk_id for item in response.results}) == 2
    assert response.results[0].provenance.document_id == DOC_A
    assert response.results[0].sources == (RetrievalSearchMode.KEYWORD, RetrievalSearchMode.VECTOR)
    assert response.results[0].final_score == pytest.approx(0.7)
    assert response.results[1].provenance.document_id == DOC_B
    assert response.results[1].sources == (RetrievalSearchMode.VECTOR,)
    assert [c[0] for c in calls] == ["caller-secret-token", "caller-secret-token"]
    assert [c[1] for c in calls] == ["search_document_chunks_keyword", "match_document_chunks"]
    assert all(c[2]["match_owner_id"] == str(OWNER.principal_id) for c in calls)
    assert all(c[2]["match_document_ids"] == [str(DOC_A), str(DOC_B)] for c in calls)
    assert "caller-secret-token" not in response.model_dump_json()


def test_supabase_retrieve_maps_provider_and_request_failures_safely() -> None:
    import httpx

    settings = type("Settings", (), {"embedding_dimension": 32})()

    def timeout_client(token: str):
        class Client:
            def rpc(self, name, params):
                raise httpx.ReadTimeout("raw-provider-secret-timeout")

        return Client()

    def error_client(token: str):
        class Client:
            def rpc(self, name, params):
                raise RuntimeError("raw-secret-provider-error")

        return Client()

    repo_timeout = SupabaseRetrievalRepository(settings, client_builder=timeout_client)
    with pytest.raises(RetrievalProviderTimeout) as timeout_exc:
        repo_timeout.retrieve(
            RetrievalRequest(query="Python", mode=RetrievalSearchMode.KEYWORD),
            owner=OWNER,
            access_token="tok-1",
        )
    assert "raw-provider-secret-timeout" not in str(timeout_exc.value)
    assert "tok-1" not in str(timeout_exc.value)

    repo_err = SupabaseRetrievalRepository(settings, client_builder=error_client)
    with pytest.raises(RetrievalProviderUnavailable) as err_exc:
        repo_err.retrieve(
            RetrievalRequest(query="Python", mode=RetrievalSearchMode.KEYWORD),
            owner=OWNER,
            access_token="tok-2",
        )
    assert "raw-secret-provider-error" not in str(err_exc.value)
    assert "tok-2" not in str(err_exc.value)

    with pytest.raises(RetrievalInvalidRequest):
        repo_err.retrieve(
            RetrievalRequest(query="Python", mode=RetrievalSearchMode.HYBRID),
            owner=OWNER,
            access_token="tok-3",
        )


def test_supabase_mode_rag_service_uses_retriever_with_retrieve(monkeypatch: pytest.MonkeyPatch) -> None:
    import importlib
    import apps.api.app.main as main_module

    monkeypatch.setenv("AUTH_BACKEND", "supabase")
    monkeypatch.setenv("PERSISTENCE_BACKEND", "supabase")
    monkeypatch.setenv("DOCUMENT_PERSISTENCE_BACKEND", "supabase")
    monkeypatch.setenv("DOCUMENT_STORAGE_BACKEND", "supabase")
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_ANON_KEY", "sb_publishable_test_only")
    monkeypatch.setenv("LLM_PROVIDER", "fake")
    monkeypatch.setenv("LLM_MODEL", "deterministic-v1")
    monkeypatch.setenv("LLM_ENABLED", "true")

    from apps.api.app.config import get_settings

    get_settings.cache_clear()
    try:
        reloaded = importlib.reload(main_module)
        assert isinstance(reloaded.app.state.retrieval_repository, SupabaseRetrievalRepository)
        assert callable(getattr(reloaded.app.state.retrieval_repository, "retrieve", None))
        assert reloaded.app.state.rag_chat_service._retriever is reloaded.app.state.retrieval_repository
    finally:
        get_settings.cache_clear()
        monkeypatch.undo()
        importlib.reload(main_module)
