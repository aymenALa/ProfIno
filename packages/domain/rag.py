from __future__ import annotations

from typing import Literal, Mapping
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .context import (
    AssembledContext,
    CitationReference,
    ContextAssemblyRequest,
    ContextAssemblyError,
    ContextAssembler,
    ContextBudget,
    build_grounded_prompt,
)
from .document import DocumentError, DocumentNotFound, DocumentOwner as DocumentOwnerModel, DocumentRepository, DocumentStatus, normalize_document_filename
from .educational_agents import AgentRequest, FakeEducationalAgentTree, NativeEducationalAgentExecutor
from .conversation import (
    ConversationError,
    ConversationMessageRole,
    ConversationNotFound,
    ConversationOwner,
    ConversationOwnershipDenied,
    ConversationRecord,
    ConversationRepository,
    ConversationStatus,
    MessageRecord,
    MessageRepository,
    MessageStatus,
    SafeGenerationMetadata,
)
from .embedding import (
    EmbeddingError,
    EmbeddingGateway,
    EmbeddingInput,
    EmbeddingModelIdentifier,
    EmbeddingRequest,
)
from .llm import (
    InvalidLLMRequest,
    LLMGenerationParameters,
    LLMGateway,
    LLMGatewayError,
    LLMMessage,
    LLMMessageRole,
    LLMModelIdentifier,
    LLMProviderMetadata,
    LLMUsage,
)
from .quota import QuotaError, QuotaService, RequestQuotaExceeded, TokenQuotaExceeded
from .runtime import (
    RAGRuntime,
    NativeRAGRuntime,
    RuntimeCompletionRequest,
    RuntimeCompletionResponse,
    RuntimeCitationInput,
    RuntimeProviderUnavailable,
)
from .retrieval import (
    HybridRetriever,
    RetrievalError,
    RetrievalFilters,
    RetrievalRequest,
    RetrievalSearchMode,
)


class RAGChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    conversation_id: UUID | None = None
    query: str = Field(min_length=1, max_length=4_000)
    document_ids: list[UUID] = Field(default_factory=list, max_length=50)
    top_k: int = Field(default=10, gt=0, le=20)
    min_score: float = Field(default=0.0, ge=0.0, le=1.0)
    mode: RetrievalSearchMode = RetrievalSearchMode.HYBRID
    runtime: Literal["native", "anythingllm", "hybrid"] | None = None
    rag_mode: Literal["native", "educational_tree"] | None = None

    @field_validator("query")
    @classmethod
    def validate_query(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("query must contain non-whitespace characters")
        return normalized


class RAGAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content: str = Field(min_length=1, max_length=32_000)
    citations: list[CitationReference] = Field(default_factory=list)
    generation: SafeGenerationMetadata


class RAGDiagnostics(BaseModel):
    model_config = ConfigDict(extra="forbid")

    request_id: str = Field(min_length=1, max_length=128)
    retrieval_mode: RetrievalSearchMode
    retrieved_count: int = Field(ge=0)
    selected_context_count: int = Field(ge=0)
    omitted_context_count: int = Field(ge=0)
    empty_retrieval: bool
    context_truncated: bool
    prompt_tokens: int = Field(ge=0)
    completion_tokens: int = Field(ge=0)
    total_tokens: int = Field(ge=0)


class RAGChatResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    conversation_id: UUID
    user_message_id: UUID
    assistant_message_id: UUID
    answer: RAGAnswer
    diagnostics: RAGDiagnostics


class RAGError(Exception):
    error_code = "RAG_ERROR"
    status_code = 503
    message = "The RAG request could not be completed."
    retryable = False


class RAGInvalidRequest(RAGError):
    error_code = "RAG_INVALID_REQUEST"
    status_code = 422


class RAGConversationNotFound(RAGError):
    error_code = "RAG_CONVERSATION_NOT_FOUND"
    status_code = 404


class RAGConversationOwnershipDenied(RAGError):
    error_code = "RAG_CONVERSATION_OWNERSHIP_DENIED"
    status_code = 403


class RAGDocumentNotFound(RAGError):
    error_code = "RAG_DOCUMENT_NOT_FOUND"
    status_code = 404
    message = "The selected document is not available in this session."


class RAGDocumentSelectionUnavailable(RAGError):
    error_code = "RAG_DOCUMENT_SELECTION_UNAVAILABLE"
    message = "The selected documents could not be verified."
    retryable = True


class RAGUnsupportedConversationState(RAGError):
    error_code = "RAG_CONVERSATION_STATE_UNSUPPORTED"
    status_code = 409


class RAGQuotaExceeded(RAGError):
    error_code = "RAG_QUOTA_EXCEEDED"
    status_code = 429
    retryable = True


class RAGEmbeddingUnavailable(RAGError):
    error_code = "RAG_EMBEDDING_UNAVAILABLE"
    retryable = True


class RAGEmbeddingTimeout(RAGEmbeddingUnavailable):
    error_code = "RAG_EMBEDDING_TIMEOUT"
    status_code = 504


class RAGRetrievalUnavailable(RAGError):
    error_code = "RAG_RETRIEVAL_UNAVAILABLE"
    retryable = True


class RAGContextBudgetExceeded(RAGError):
    error_code = "RAG_CONTEXT_BUDGET_EXCEEDED"
    status_code = 422


class RAGGenerationUnavailable(RAGError):
    error_code = "RAG_GENERATION_UNAVAILABLE"
    retryable = True


class RAGGenerationTimeout(RAGGenerationUnavailable):
    error_code = "RAG_LLM_PROVIDER_TIMEOUT"
    status_code = 504


class RAGRuntimeUnavailable(RAGError):
    error_code = "RAG_RUNTIME_UNAVAILABLE"
    status_code = 503
    message = "The selected runtime is not available."


class RAGEducationalTreeRejected(RAGError):
    error_code = "RAG_EDUCATIONAL_TREE_REJECTED"
    status_code = 422
    message = "The educational response could not be verified against the controlled context."


class RAGPersistenceFailed(RAGError):
    error_code = "RAG_PERSISTENCE_FAILED"
    retryable = True


class RAGChatService:
    """Provider-neutral RAG vertical slice; HTTP and provider SDKs stay outside."""

    def __init__(
        self,
        conversations: ConversationRepository,
        messages: MessageRepository,
        embedding_gateway: EmbeddingGateway,
        retriever: HybridRetriever,
        context_assembler: ContextAssembler,
        llm_gateway: LLMGateway,
        quota_service: QuotaService,
        *,
        document_repository: DocumentRepository | None = None,
        embedding_provider: str = "fake",
        embedding_model: str = "deterministic-v1",
        embedding_dimension: int = 32,
        llm_provider: str = "fake",
        llm_model: str = "deterministic-v1",
        max_input_tokens: int = 8_000,
        max_output_tokens: int = 1_000,
        context_budget: ContextBudget | None = None,
        runtime: RAGRuntime | None = None,
        runtimes: Mapping[str, RAGRuntime] | None = None,
        available_runtimes: set[str] | None = None,
        default_runtime_name: str = "native",
        educational_tree: FakeEducationalAgentTree | None = None,
        educational_executor: NativeEducationalAgentExecutor | None = None,
        educational_tree_enabled: bool = False,
        default_rag_mode: str = "native",
    ) -> None:
        self._conversations = conversations
        self._messages = messages
        self._embedding_gateway = embedding_gateway
        self._retriever = retriever
        self._context_assembler = context_assembler
        self._llm_gateway = llm_gateway
        self._runtime = runtime or NativeRAGRuntime(llm_gateway)
        self._runtimes = dict(runtimes or {default_runtime_name: self._runtime})
        self._available_runtimes = set(available_runtimes or self._runtimes.keys())
        self._default_runtime_name = default_runtime_name
        self._educational_tree = educational_tree
        self._educational_executor = educational_executor
        self._educational_tree_enabled = educational_tree_enabled
        self._default_rag_mode = default_rag_mode
        self._quota_service = quota_service
        self._document_repository = document_repository
        self._embedding_provider = embedding_provider
        self._embedding_model = embedding_model
        self._embedding_dimension = embedding_dimension
        self._llm_provider = llm_provider
        self._llm_model = llm_model
        self._max_input_tokens = max_input_tokens
        self._max_output_tokens = max_output_tokens
        self._context_budget = context_budget or ContextBudget(
            max_context_characters=24_000,
            max_estimated_tokens=6_000,
            reserved_output_tokens=max_output_tokens,
        )

    def execute(
        self,
        *,
        owner: ConversationOwner,
        request: RAGChatRequest,
        request_id: str,
        access_token: str | None = None,
    ) -> RAGChatResponse:
        selected_runtime = self._resolve_runtime(request.runtime)
        selected_rag_mode = self._resolve_rag_mode(request.rag_mode)
        try:
            self._quota_service.admit_request(owner.quota_principal(), request_id=request_id)
        except (RequestQuotaExceeded, TokenQuotaExceeded, QuotaError):
            raise RAGQuotaExceeded() from None

        self._validate_document_selection(request, owner, access_token=access_token)
        conversation, created_conversation = self._load_or_create(
            request.conversation_id, owner, access_token=access_token
        )
        try:
            document_owner = self._document_owner(owner)
            retrieval_mode = self._effective_retrieval_mode(request.mode)
            query_vector = (
                self._query_vector(request, request_id)
                if retrieval_mode is not RetrievalSearchMode.KEYWORD
                else None
            )
            retrieval = self._retriever.retrieve(
                RetrievalRequest(
                    query=request.query,
                    filters=RetrievalFilters(document_ids=request.document_ids),
                    top_k=request.top_k,
                    min_score=request.min_score,
                    mode=retrieval_mode,
                    keyword_weight=0.5,
                    vector_weight=0.5,
                    request_id=request_id,
                ),
                owner=document_owner,
                query_vector=query_vector,
                access_token=access_token,
            )
            assembled = self._context_assembler.assemble(
                ContextAssemblyRequest(
                    query=request.query,
                    retrieval_results=retrieval.results,
                    budget=self._context_budget,
                    request_id=request_id,
                )
            )
            citations = self._enrich_citation_filenames(
                assembled.citations,
                owner,
                access_token=access_token,
            )
            generated = self._generate(
                request,
                assembled,
                owner,
                request_id,
                selected_runtime,
                selected_rag_mode,
            )
            user_message, assistant_message = self._persist(
                conversation,
                owner,
                request,
                generated,
                citations,
                access_token=access_token,
            )
            return RAGChatResponse(
                conversation_id=conversation.id,
                user_message_id=user_message.id,
                assistant_message_id=assistant_message.id,
                answer=RAGAnswer(
                    content=generated.content,
                    citations=citations,
                    generation=SafeGenerationMetadata(
                        provider=generated.provider.provider,
                        model=generated.provider.model,
                        finish_reason=generated.finish_reason,
                        usage=generated.usage,
                    ),
                ),
                diagnostics=RAGDiagnostics(
                    request_id=request_id,
                    retrieval_mode=retrieval.diagnostics.mode,
                    retrieved_count=len(retrieval.results),
                    selected_context_count=assembled.diagnostics.selected_chunk_count,
                    omitted_context_count=assembled.diagnostics.omitted_chunk_count,
                    empty_retrieval=not retrieval.results,
                    context_truncated=assembled.diagnostics.truncated,
                    prompt_tokens=generated.usage.prompt_tokens,
                    completion_tokens=generated.usage.completion_tokens,
                    total_tokens=generated.usage.total_tokens,
                ),
            )
        except RAGError:
            self._cleanup_new_conversation(conversation, owner, created_conversation, access_token)
            raise
        except (EmbeddingError, RetrievalError, ContextAssemblyError, LLMGatewayError, ConversationError, Exception) as error:
            self._cleanup_new_conversation(conversation, owner, created_conversation, access_token)
            raise self._map_error(error) from None

    def _resolve_runtime(self, requested: str | None) -> RAGRuntime:
        name = requested or self._default_runtime_name
        if name not in self._available_runtimes:
            raise RAGRuntimeUnavailable()
        runtime = self._runtimes.get(name)
        if runtime is None:
            raise RAGRuntimeUnavailable()
        return runtime

    def _resolve_rag_mode(self, requested: str | None) -> str:
        mode = requested or self._default_rag_mode
        if mode == "native":
            return mode
        if mode == "educational_tree" and self._educational_tree_enabled and (
            self._educational_tree is not None or self._educational_executor is not None
        ):
            return mode
        raise RAGRuntimeUnavailable()

    def _validate_document_selection(
        self,
        request: RAGChatRequest,
        owner: ConversationOwner,
        *,
        access_token: str | None,
    ) -> None:
        if not request.document_ids or self._document_repository is None:
            return
        document_owner = self._document_owner(owner)
        for document_id in request.document_ids:
            try:
                document = self._document_repository.get(
                    document_id,
                    owner=document_owner,
                    access_token=access_token,
                )
            except DocumentNotFound:
                document = None
            except DocumentError:
                raise RAGDocumentSelectionUnavailable() from None
            if document is None or document.status.value != "ready":
                raise RAGDocumentNotFound() from None

    @staticmethod
    def _document_owner(owner: ConversationOwner) -> DocumentOwnerModel:
        return DocumentOwnerModel(
            principal_type=owner.principal_type,
            principal_id=owner.principal_id,
            session_id=owner.session_id,
        )

    def _enrich_citation_filenames(
        self,
        citations: list[CitationReference],
        owner: ConversationOwner,
        *,
        access_token: str | None,
    ) -> list[CitationReference]:
        if not citations or self._document_repository is None:
            return citations
        document_owner = self._document_owner(owner)
        filenames: dict[UUID, str] = {}
        for citation in citations:
            if citation.document_id in filenames:
                continue
            try:
                document = self._document_repository.get(
                    citation.document_id,
                    owner=document_owner,
                    access_token=access_token,
                )
                if document is not None and document.status is not DocumentStatus.DELETED:
                    filename = normalize_document_filename(document.original_filename)
                    if filename:
                        filenames[citation.document_id] = filename
            except Exception:
                # Citation enrichment is optional. Retrieval and generation remain
                # successful when metadata lookup is unavailable or denied.
                continue
        return [
            citation.model_copy(update={"document_filename": filenames.get(citation.document_id)})
            for citation in citations
        ]

    def _effective_retrieval_mode(self, requested: RetrievalSearchMode) -> RetrievalSearchMode:
        # Deterministic 32-dimensional vectors are useful for exercising the
        # vector boundary, but they do not carry semantic meaning. Keep explicit
        # vector mode available while making hybrid RAG keyword-authoritative
        # until a real embedding provider is configured.
        if self._embedding_provider == "fake" and requested is RetrievalSearchMode.HYBRID:
            return RetrievalSearchMode.KEYWORD
        return requested

    def _query_vector(self, request: RAGChatRequest, request_id: str):
        try:
            return self._embedding_gateway.embed(
                EmbeddingRequest(
                    model=EmbeddingModelIdentifier(provider=self._embedding_provider, model=self._embedding_model),
                    input=EmbeddingInput(input_id="rag-query", text=request.query),
                    dimension=self._embedding_dimension,
                ),
                request_id=request_id,
            ).vector
        except Exception as error:
            if isinstance(error, EmbeddingError):
                if error.error_code == "EMBEDDING_PROVIDER_TIMEOUT":
                    raise RAGEmbeddingTimeout() from None
                raise RAGEmbeddingUnavailable() from None
            raise

    def _generate(
        self,
        request: RAGChatRequest,
        context: AssembledContext,
        owner: ConversationOwner,
        request_id: str,
        runtime: RAGRuntime,
        rag_mode: str,
    ):
        if rag_mode == "educational_tree":
            return self._generate_with_educational_tree(request, context, owner, request_id)
        grounded_prompt = build_grounded_prompt(
            query=request.query,
            context=context,
            selected_document=bool(request.document_ids),
        )
        try:
            generated = runtime.complete(
                RuntimeCompletionRequest(
                    question=request.query,
                    model=LLMModelIdentifier(provider=self._llm_provider, model=self._llm_model),
                    grounded_context=context.context_text,
                    citations=[
                        RuntimeCitationInput(
                            ordinal=citation.ordinal,
                            page_number=citation.page_number,
                            section=citation.section,
                            source_format=citation.source_format,
                            document_filename=citation.document_filename,
                            final_score=citation.final_score,
                        )
                        for citation in context.citations
                    ],
                    parameters=LLMGenerationParameters(max_output_tokens=self._max_output_tokens),
                    max_input_tokens=self._max_input_tokens,
                    messages=[
                        LLMMessage(
                            role=LLMMessageRole.SYSTEM,
                            content=grounded_prompt.system_instruction,
                        ),
                        LLMMessage(role=LLMMessageRole.USER, content=grounded_prompt.user_message),
                    ],
                ),
                quota_principal=owner.quota_principal(),
                request_id=request_id,
            )
            if request.document_ids and not grounded_prompt.has_evidence:
                return generated.model_copy(
                    update={
                        "content": "I couldn't find that information in the selected document."
                    }
                )
            return generated
        except RuntimeProviderUnavailable:
            raise RAGRuntimeUnavailable() from None
        except LLMGatewayError as error:
            if error.error_code in {"LLM_PROVIDER_TIMEOUT", "RUNTIME_PROVIDER_TIMEOUT"}:
                raise RAGGenerationTimeout() from None
            raise RAGGenerationUnavailable() from None

    def _generate_with_educational_tree(
        self,
        request: RAGChatRequest,
        context: AssembledContext,
        owner: ConversationOwner,
        request_id: str,
    ):
        if not self._educational_tree_enabled or (self._educational_tree is None and self._educational_executor is None):
            raise RAGRuntimeUnavailable()
        agent_request = AgentRequest(
            question=request.query,
            controlled_context=context.context_text,
            citations=[
                RuntimeCitationInput(
                    ordinal=citation.ordinal,
                    page_number=citation.page_number,
                    section=citation.section,
                    source_format=citation.source_format,
                    document_filename=citation.document_filename,
                    final_score=citation.final_score,
                )
                for citation in context.citations
            ],
            complexity="complex",
        )
        if self._educational_executor is not None:
            educational = self._educational_executor.execute(
                agent_request,
                quota_principal=owner.quota_principal(),
                request_id=request_id,
            )
        else:
            educational = self._educational_tree.run_with_context(agent_request, request_id=request_id)
        if educational.error_category is not None or educational.answer is None:
            if educational.error_category == "tree_disabled":
                raise RAGRuntimeUnavailable()
            if educational.error_category == "provider_timeout":
                raise RAGGenerationTimeout() from None
            if educational.error_category in {"provider_unavailable", "provider_rate_limited", "provider_quota_exceeded"}:
                raise RAGGenerationUnavailable() from None
            raise RAGEducationalTreeRejected() from None
        return RuntimeCompletionResponse(
            content=educational.answer,
            usage=educational.usage or LLMUsage(prompt_tokens=0, completion_tokens=0, total_tokens=0),
            finish_reason=educational.finish_reason,
            provider=LLMProviderMetadata(
                provider=(educational.provider.provider if educational.provider else "educational-tree"),
                model=(educational.provider.model if educational.provider else "deterministic-v1"),
                request_id=request_id,
            ),
            citations=educational.citations,
            graph_focus_hint=None,
            tool_calls=[],
        )

    def _persist(
        self,
        conversation: ConversationRecord,
        owner: ConversationOwner,
        request: RAGChatRequest,
        generated,
        citations: list[CitationReference],
        *,
        access_token: str | None,
    ):
        from datetime import datetime, timezone

        now = datetime.now(timezone.utc)
        try:
            user = self._messages.create(MessageRecord(id=uuid4(), conversation_id=conversation.id, owner=owner, role=ConversationMessageRole.USER, content=request.query, status=MessageStatus.COMPLETED, created_at=now, input_tokens=generated.usage.prompt_tokens), access_token=access_token)
            safe_citations = [
                {
                    "citation_id": citation.citation_id,
                    "ordinal": citation.ordinal,
                    "page_number": citation.page_number,
                    "section": citation.section,
                    "source_format": citation.source_format,
                    "document_filename": citation.document_filename,
                    "final_score": citation.final_score,
                }
                for citation in citations
            ]
            assistant = self._messages.create(
                MessageRecord(
                    id=uuid4(),
                    conversation_id=conversation.id,
                    owner=owner,
                    role=ConversationMessageRole.ASSISTANT,
                    content=generated.content,
                    status=MessageStatus.COMPLETED,
                    created_at=now,
                    input_tokens=generated.usage.prompt_tokens,
                    output_tokens=generated.usage.completion_tokens,
                    usage=generated.usage,
                    metadata={"citations": safe_citations},
                ),
                access_token=access_token,
            )
            return user, assistant
        except Exception as error:
            raise RAGPersistenceFailed() from error

    def _load_or_create(self, conversation_id: UUID | None, owner: ConversationOwner, *, access_token: str | None):
        if conversation_id is None:
            try:
                return self._conversations.create(owner, access_token=access_token), True
            except Exception as error:
                raise RAGPersistenceFailed() from error
        try:
            conversation = self._conversations.get(conversation_id, owner=owner, access_token=access_token)
        except Exception as error:
            raise RAGPersistenceFailed() from error
        if conversation is None:
            raise RAGConversationNotFound()
        if not conversation.owner.matches(owner):
            raise RAGConversationOwnershipDenied()
        if conversation.status is ConversationStatus.ARCHIVED:
            raise RAGUnsupportedConversationState()
        return conversation, False

    def _cleanup_new_conversation(self, conversation: ConversationRecord, owner: ConversationOwner, created: bool, access_token: str | None) -> None:
        if not created:
            return
        try:
            self._messages.delete_for_conversation(conversation.id, owner=owner, access_token=access_token)
            self._conversations.delete(conversation.id, owner=owner, access_token=access_token)
        except Exception:
            pass

    @staticmethod
    def _map_error(error: Exception) -> RAGError:
        if isinstance(error, RAGError):
            return error
        if isinstance(error, ConversationOwnershipDenied):
            return RAGConversationOwnershipDenied()
        if isinstance(error, ConversationNotFound):
            return RAGConversationNotFound()
        if isinstance(error, EmbeddingError):
            if error.error_code == "EMBEDDING_PROVIDER_TIMEOUT":
                return RAGEmbeddingTimeout()
            return RAGEmbeddingUnavailable()
        if isinstance(error, RetrievalError):
            return RAGRetrievalUnavailable()
        if isinstance(error, ContextAssemblyError):
            return RAGContextBudgetExceeded()
        if isinstance(error, LLMGatewayError):
            return RAGGenerationUnavailable()
        return RAGPersistenceFailed()
