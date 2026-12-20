from __future__ import annotations

from uuid import UUID

import pytest

from packages.db.document_chunk_repository import InMemoryDocumentChunkRepository
from packages.domain.context import DeterministicContextAssembler
from packages.domain.conversation import ConversationOwner, InMemoryConversationRepository, InMemoryMessageRepository
from packages.domain.embedding import FakeEmbeddingGateway
from packages.domain.llm import FakeLLMGateway
from packages.domain.quota import InMemoryQuotaRepository, QuotaService
from packages.domain.rag import RAGChatRequest, RAGChatService, RAGGenerationUnavailable, RAGQuotaExceeded
from packages.domain.retrieval import (
    FusedRetrievalResult,
    HybridRetrievalResponse,
    RetrievalDiagnostics,
    RetrievalProvenance,
    RetrievalSearchMode,
)


OWNER = ConversationOwner(principal_type="anonymous", principal_id=UUID("11111111-1111-4111-8111-111111111111"), session_id=UUID("22222222-2222-4222-8222-222222222222"))


class FakeRetriever:
    def __init__(self, results=None) -> None:
        self.results = results or []
        self.modes: list[RetrievalSearchMode] = []

    def retrieve(self, request, *, owner, query_vector=None, access_token=None):
        self.modes.append(request.mode)
        return HybridRetrievalResponse(
            results=self.results,
            diagnostics=RetrievalDiagnostics(
                request_id=request.request_id,
                mode=request.mode,
                keyword_count=len(self.results),
                vector_count=len(self.results),
                fused_count=len(self.results),
            ),
        )


def make_result() -> FusedRetrievalResult:
    return FusedRetrievalResult(
        content="owned indexed context",
        provenance=RetrievalProvenance(
            document_id=UUID("33333333-3333-4333-8333-333333333333"),
            chunk_id=UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"),
            chunk_key="chunk-0",
            ordinal=0,
            page_number=2,
            section="Security",
            source_format="text",
            content_sha256="a" * 64,
            start_offset=10,
            end_offset=31,
        ),
        keyword_score=0.8,
        vector_score=0.7,
        final_score=0.75,
        sources=(RetrievalSearchMode.HYBRID,),
    )


def service(*, retriever=None, llm=None, quota=None, embedding=None) -> tuple[RAGChatService, QuotaService, InMemoryMessageRepository]:
    quota = quota or QuotaService(InMemoryQuotaRepository(), request_limit_per_minute=10, token_limit_per_day=10_000)
    messages = InMemoryMessageRepository()
    return (
        RAGChatService(
            InMemoryConversationRepository(),
            messages,
            embedding or FakeEmbeddingGateway(),
            retriever or FakeRetriever([make_result()]),
            DeterministicContextAssembler(),
            llm or FakeLLMGateway(quota_service=quota),
            quota,
            embedding_provider="fake",
            embedding_model="deterministic-v1",
            llm_provider="fake",
            llm_model="deterministic-v1",
            max_output_tokens=32,
        ),
        quota,
        messages,
    )


def test_successful_rag_turn_persists_messages_and_only_returns_selected_citations() -> None:
    retriever = FakeRetriever([make_result()])
    rag, quota, messages = service(retriever=retriever)

    response = rag.execute(
        owner=OWNER,
        request=RAGChatRequest(query="Explain ownership", mode=RetrievalSearchMode.HYBRID),
        request_id="rag-1",
    )

    assert response.answer.citations[0].chunk_id == make_result().provenance.chunk_id
    assert response.diagnostics.selected_context_count == 1
    assert response.diagnostics.empty_retrieval is False
    assert retriever.modes == [RetrievalSearchMode.HYBRID]
    assert len(messages.list_for_conversation(response.conversation_id, owner=OWNER)) == 2
    assert quota.token_status(OWNER.quota_principal()).reserved == 0


def test_keyword_mode_does_not_require_query_embedding_and_zero_results_have_no_citations() -> None:
    retriever = FakeRetriever([])
    rag, _, _ = service(retriever=retriever, embedding=FakeEmbeddingGateway(failure="unavailable"))

    response = rag.execute(
        owner=OWNER,
        request=RAGChatRequest(query="No indexed result", mode=RetrievalSearchMode.KEYWORD),
        request_id="rag-keyword",
    )

    assert response.answer.citations == []
    assert response.diagnostics.empty_retrieval is True
    assert retriever.modes == [RetrievalSearchMode.KEYWORD]


def test_embedding_and_llm_failures_are_safe_and_quota_is_released() -> None:
    rag, quota, _ = service(embedding=FakeEmbeddingGateway(failure="unavailable"))
    with pytest.raises(Exception) as embedding_error:
        rag.execute(owner=OWNER, request=RAGChatRequest(query="embedding failure"), request_id="embed-fail")
    assert getattr(embedding_error.value, "error_code", "") == "RAG_EMBEDDING_UNAVAILABLE"
    assert quota.token_status(OWNER.quota_principal()).reserved == 0

    failing_quota = QuotaService(InMemoryQuotaRepository(), request_limit_per_minute=10, token_limit_per_day=1)
    rag, quota, _ = service(quota=failing_quota, llm=FakeLLMGateway(quota_service=failing_quota, failure="timeout"))
    with pytest.raises(RAGGenerationUnavailable):
        rag.execute(owner=OWNER, request=RAGChatRequest(query="llm failure"), request_id="llm-fail")
    assert quota.token_status(OWNER.quota_principal()).reserved == 0


def test_request_quota_is_mapped_without_provider_fallback() -> None:
    quota = QuotaService(InMemoryQuotaRepository(), request_limit_per_minute=1, token_limit_per_day=10_000)
    rag, _, _ = service(quota=quota)
    rag.execute(owner=OWNER, request=RAGChatRequest(query="first"), request_id="one")

    with pytest.raises(RAGQuotaExceeded):
        rag.execute(owner=OWNER, request=RAGChatRequest(query="second"), request_id="two")
