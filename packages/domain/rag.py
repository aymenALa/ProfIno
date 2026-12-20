from __future__ import annotations

from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .context import (
    AssembledContext,
    CitationReference,
    ContextAssemblyRequest,
    ContextAssemblyError,
    ContextAssembler,
    ContextBudget,
)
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
    LLMCompletionRequest,
    LLMGenerationParameters,
    LLMGateway,
    LLMGatewayError,
    LLMMessage,
    LLMMessageRole,
    LLMModelIdentifier,
)
from .quota import QuotaError, QuotaService, RequestQuotaExceeded, TokenQuotaExceeded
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
        embedding_provider: str = "fake",
        embedding_model: str = "deterministic-v1",
        embedding_dimension: int = 32,
        llm_provider: str = "fake",
        llm_model: str = "deterministic-v1",
        max_input_tokens: int = 8_000,
        max_output_tokens: int = 1_000,
        context_budget: ContextBudget | None = None,
    ) -> None:
        self._conversations = conversations
        self._messages = messages
        self._embedding_gateway = embedding_gateway
        self._retriever = retriever
        self._context_assembler = context_assembler
        self._llm_gateway = llm_gateway
        self._quota_service = quota_service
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
        try:
            self._quota_service.admit_request(owner.quota_principal(), request_id=request_id)
        except (RequestQuotaExceeded, TokenQuotaExceeded, QuotaError):
            raise RAGQuotaExceeded() from None

        conversation, created_conversation = self._load_or_create(
            request.conversation_id, owner, access_token=access_token
        )
        try:
            query_vector = self._query_vector(request, request_id) if request.mode is not RetrievalSearchMode.KEYWORD else None
            retrieval = self._retriever.retrieve(
                RetrievalRequest(
                    query=request.query,
                    filters=RetrievalFilters(document_ids=request.document_ids),
                    top_k=request.top_k,
                    min_score=request.min_score,
                    mode=request.mode,
                    keyword_weight=0.5,
                    vector_weight=0.5,
                    request_id=request_id,
                ),
                owner=owner,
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
            generated = self._generate(request, assembled, owner, request_id)
            user_message, assistant_message = self._persist(
                conversation, owner, request, generated, access_token=access_token
            )
            return RAGChatResponse(
                conversation_id=conversation.id,
                user_message_id=user_message.id,
                assistant_message_id=assistant_message.id,
                answer=RAGAnswer(
                    content=generated.content,
                    citations=assembled.citations,
                    generation=SafeGenerationMetadata(
                        provider=generated.provider.provider,
                        model=generated.provider.model,
                        finish_reason=generated.finish_reason,
                        usage=generated.usage,
                    ),
                ),
                diagnostics=RAGDiagnostics(
                    request_id=request_id,
                    retrieval_mode=request.mode,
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

    def _generate(self, request: RAGChatRequest, context: AssembledContext, owner: ConversationOwner, request_id: str):
        context_text = context.context_text or "(No relevant indexed context was found.)"
        prompt = f"Question:\n{request.query}\n\nRetrieved context:\n{context_text}"
        try:
            return self._llm_gateway.complete(
                LLMCompletionRequest(
                    model=LLMModelIdentifier(provider=self._llm_provider, model=self._llm_model),
                    messages=[
                        LLMMessage(
                            role=LLMMessageRole.SYSTEM,
                            content="Answer using the supplied context. Never invent citations or claim fake-provider output is authoritative.",
                        ),
                        LLMMessage(role=LLMMessageRole.USER, content=prompt),
                    ],
                    parameters=LLMGenerationParameters(max_output_tokens=self._max_output_tokens),
                    max_input_tokens=self._max_input_tokens,
                ),
                quota_principal=owner.quota_principal(),
                request_id=request_id,
            )
        except LLMGatewayError as error:
            if error.error_code == "LLM_PROVIDER_TIMEOUT":
                raise RAGGenerationTimeout() from None
            raise RAGGenerationUnavailable() from None

    def _persist(self, conversation: ConversationRecord, owner: ConversationOwner, request: RAGChatRequest, generated, *, access_token: str | None):
        from datetime import datetime, timezone

        now = datetime.now(timezone.utc)
        try:
            user = self._messages.create(MessageRecord(id=uuid4(), conversation_id=conversation.id, owner=owner, role=ConversationMessageRole.USER, content=request.query, status=MessageStatus.COMPLETED, created_at=now, input_tokens=generated.usage.prompt_tokens), access_token=access_token)
            assistant = self._messages.create(MessageRecord(id=uuid4(), conversation_id=conversation.id, owner=owner, role=ConversationMessageRole.ASSISTANT, content=generated.content, status=MessageStatus.COMPLETED, created_at=now, input_tokens=generated.usage.prompt_tokens, output_tokens=generated.usage.completion_tokens, usage=generated.usage), access_token=access_token)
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
