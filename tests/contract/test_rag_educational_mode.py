from __future__ import annotations

from uuid import UUID

import pytest

from packages.domain.context import DeterministicContextAssembler
from packages.domain.conversation import ConversationOwner, InMemoryConversationRepository, InMemoryMessageRepository
from packages.domain.educational_agents import FakeEducationalAgentTree, NativeEducationalAgentExecutor
from packages.domain.embedding import FakeEmbeddingGateway
from packages.domain.llm import FakeLLMGateway, LLMModelIdentifier
from packages.domain.quota import InMemoryQuotaRepository, QuotaService
from packages.domain.rag import (
    RAGEducationalTreeRejected,
    RAGChatRequest,
    RAGChatService,
    RAGRuntimeUnavailable,
)
from packages.domain.retrieval import (
    FusedRetrievalResult,
    HybridRetrievalResponse,
    RetrievalDiagnostics,
    RetrievalProvenance,
    RetrievalSearchMode,
)
from apps.api.app.config import Settings
from packages.domain.tools import ProfInoToolOrchestrator, ProfInoToolRegistry


OWNER = ConversationOwner(
    principal_type="anonymous",
    principal_id=UUID("11111111-1111-4111-8111-111111111111"),
    session_id=UUID("22222222-2222-4222-8222-222222222222"),
)


def _service(
    *,
    tree_enabled: bool,
    default_mode: str = "native",
    verifier_passes: bool = True,
    empty: bool = False,
    native_executor: bool = False,
):
    quota = QuotaService(InMemoryQuotaRepository(), request_limit_per_minute=10, token_limit_per_day=10_000)

    class ControlledRetriever:
        def retrieve(self, request, *, owner, query_vector=None, access_token=None):
            results = [] if empty else [
                FusedRetrievalResult(
                    content="controlled educational evidence",
                    provenance=RetrievalProvenance(
                        document_id=UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"),
                        chunk_id=UUID("bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"),
                        chunk_key="chunk-0",
                        ordinal=0,
                        page_number=1,
                        section="Overview",
                        source_format="text",
                        content_sha256="a" * 64,
                        start_offset=0,
                        end_offset=30,
                    ),
                    keyword_score=0.8,
                    vector_score=0.7,
                    final_score=0.75,
                    sources=(RetrievalSearchMode.KEYWORD,),
                )
            ]
            return HybridRetrievalResponse(
                results=results,
                diagnostics=RetrievalDiagnostics(
                    request_id=request.request_id,
                    mode=request.mode,
                    keyword_count=len(results),
                    vector_count=len(results),
                    fused_count=len(results),
                ),
            )

    tree_registry = ProfInoToolRegistry(
        __import__("packages.domain.document", fromlist=["InMemoryDocumentRepository"]).InMemoryDocumentRepository(),
        enabled=True,
    )
    tree = FakeEducationalAgentTree(
        ProfInoToolOrchestrator(tree_registry),
        enabled=tree_enabled,
        verifier_passes=verifier_passes,
    )
    messages = InMemoryMessageRepository()
    gateway = FakeLLMGateway(quota_service=quota)
    service = RAGChatService(
        InMemoryConversationRepository(),
        messages,
        FakeEmbeddingGateway(),
        ControlledRetriever(),
        DeterministicContextAssembler(),
        gateway,
        quota,
        embedding_provider="fake",
        embedding_model="deterministic-v1",
        llm_provider="fake",
        llm_model="deterministic-v1",
        max_output_tokens=32,
        educational_tree=tree,
        educational_executor=(
            NativeEducationalAgentExecutor(
                gateway,
                model=LLMModelIdentifier(provider="fake", model="deterministic-v1"),
                max_output_tokens=32,
            )
            if native_executor
            else None
        ),
        educational_tree_enabled=tree_enabled,
        default_rag_mode=default_mode,
    )
    return service, messages


def test_native_remains_default_and_educational_mode_is_opt_in() -> None:
    settings = Settings(_env_file=None)
    assert settings.rag_mode == "native"
    assert settings.educational_tree_enabled is False
    assert Settings(_env_file=None, rag_mode="educational_tree", educational_tree_enabled=True).rag_mode == "educational_tree"

    native, _ = _service(tree_enabled=False)
    response = native.execute(owner=OWNER, request=RAGChatRequest(query="native"), request_id="native")
    assert response.answer.generation.provider == "fake"

    disabled, _ = _service(tree_enabled=False)
    with pytest.raises(RAGRuntimeUnavailable):
        disabled.execute(
            owner=OWNER,
            request=RAGChatRequest(query="tree", rag_mode="educational_tree"),
            request_id="disabled-tree",
        )


def test_explicit_educational_tree_uses_controlled_context_and_persists_messages() -> None:
    service, messages = _service(tree_enabled=True)

    response = service.execute(
        owner=OWNER,
        request=RAGChatRequest(query="Explain the controlled context", rag_mode="educational_tree"),
        request_id="tree-success",
    )

    assert response.answer.generation.provider == "educational-tree"
    assert response.answer.content.startswith("A deterministic educational explanation")
    assert response.conversation_id
    assert len(messages.list_for_conversation(response.conversation_id, owner=OWNER)) == 2
    assert "owner_id" not in response.model_dump_json()
    assert "storage_path" not in response.model_dump_json()


def test_explicit_educational_tree_can_execute_through_the_native_llm_gateway() -> None:
    service, _ = _service(tree_enabled=True, native_executor=True)

    response = service.execute(
        owner=OWNER,
        request=RAGChatRequest(query="Explain the controlled context", rag_mode="educational_tree"),
        request_id="native-tree-gateway",
    )

    assert response.answer.generation.provider == "fake"
    assert response.diagnostics.total_tokens > 0
    assert response.answer.citations


def test_default_educational_mode_requires_explicit_enablement_and_has_no_fallback() -> None:
    service, _ = _service(tree_enabled=False, default_mode="educational_tree")

    with pytest.raises(RAGRuntimeUnavailable):
        service.execute(owner=OWNER, request=RAGChatRequest(query="default tree"), request_id="default-tree")


def test_verifier_rejection_and_no_context_are_safe() -> None:
    rejected, _ = _service(tree_enabled=True, verifier_passes=False)
    with pytest.raises(RAGEducationalTreeRejected):
        rejected.execute(
            owner=OWNER,
            request=RAGChatRequest(query="unsupported", rag_mode="educational_tree"),
            request_id="reject-tree",
        )

    no_context, _ = _service(tree_enabled=True, empty=True)
    with pytest.raises(RAGEducationalTreeRejected):
        no_context.execute(
            owner=OWNER,
            request=RAGChatRequest(query="no context", rag_mode="educational_tree"),
            request_id="empty-tree",
        )
