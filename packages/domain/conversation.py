from __future__ import annotations

from datetime import datetime, timezone
from enum import StrEnum
from typing import Protocol
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .llm import (
    InvalidLLMRequest,
    LLMCompletionRequest,
    LLMFinishReason,
    LLMGateway,
    LLMGatewayError,
    LLMMessage,
    LLMMessageRole,
    LLMModelIdentifier,
    LLMUsage,
)
from .quota import (
    QuotaError,
    QuotaPrincipal,
    QuotaService,
    RequestQuotaExceeded,
    TokenQuotaExceeded,
)


UTC = timezone.utc


class ConversationStatus(StrEnum):
    ACTIVE = "active"
    ARCHIVED = "archived"


class ConversationMessageRole(StrEnum):
    USER = "user"
    ASSISTANT = "assistant"


class MessageStatus(StrEnum):
    COMPLETED = "completed"
    FAILED = "failed"


class ConversationOwner(BaseModel):
    """Safe ownership metadata; credentials are intentionally not accepted."""

    model_config = ConfigDict(extra="forbid")

    principal_type: str = Field(min_length=1, max_length=32)
    principal_id: UUID
    session_id: UUID | None = None

    def matches(self, other: ConversationOwner) -> bool:
        return (
            self.principal_type == other.principal_type
            and self.principal_id == other.principal_id
            and self.session_id == other.session_id
        )

    def quota_principal(self) -> QuotaPrincipal:
        return QuotaPrincipal(
            principal_type=self.principal_type,
            principal_id=self.principal_id,
            session_id=self.session_id,
        )


class ConversationRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    owner: ConversationOwner
    status: ConversationStatus = ConversationStatus.ACTIVE
    created_at: datetime
    updated_at: datetime


class MessageRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    conversation_id: UUID
    owner: ConversationOwner
    role: ConversationMessageRole
    content: str = Field(min_length=1, max_length=32_000)
    status: MessageStatus
    usage: LLMUsage | None = None
    created_at: datetime


class ChatTurnRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    conversation_id: UUID | None = None
    message: str = Field(min_length=1, max_length=32_000)

    @field_validator("message")
    @classmethod
    def validate_message(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("message must contain non-whitespace characters")
        return normalized


class SafeGenerationMetadata(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: str = Field(min_length=1, max_length=64)
    model: str = Field(min_length=1, max_length=128)
    finish_reason: LLMFinishReason
    usage: LLMUsage


class ChatTurnResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    conversation_id: UUID
    user_message_id: UUID
    assistant_message_id: UUID
    assistant_content: str = Field(min_length=1, max_length=32_000)
    generation: SafeGenerationMetadata
    request_id: str = Field(min_length=1, max_length=128)


class ConversationError(Exception):
    status_code = 500
    error_code = "CONVERSATION_ERROR"
    message = "The conversation could not be processed."
    retryable = False


class ConversationNotFound(ConversationError):
    status_code = 404
    error_code = "CONVERSATION_NOT_FOUND"
    message = "The conversation was not found."


class ConversationOwnershipDenied(ConversationError):
    status_code = 403
    error_code = "CONVERSATION_OWNERSHIP_DENIED"
    message = "The conversation does not belong to the current identity."


class InvalidChatMessage(ConversationError):
    status_code = 422
    error_code = "CHAT_MESSAGE_INVALID"
    message = "The chat message is invalid."


class ChatQuotaExceeded(ConversationError):
    status_code = 429
    error_code = "CHAT_QUOTA_EXCEEDED"
    message = "The chat quota has been exceeded."
    retryable = True


class ChatGenerationFailed(ConversationError):
    status_code = 503
    error_code = "CHAT_GENERATION_FAILED"
    message = "The chat generation could not be completed."
    retryable = True


class ConversationRepository(Protocol):
    def create(self, owner: ConversationOwner) -> ConversationRecord: ...

    def get(self, conversation_id: UUID) -> ConversationRecord | None: ...


class MessageRepository(Protocol):
    def create(self, message: MessageRecord) -> MessageRecord: ...

    def list_for_conversation(self, conversation_id: UUID) -> list[MessageRecord]: ...


class InMemoryConversationRepository:
    """Deterministic temporary adapter; future persistence can replace this port."""

    def __init__(self) -> None:
        self._conversations: dict[UUID, ConversationRecord] = {}

    def create(self, owner: ConversationOwner) -> ConversationRecord:
        now = datetime.now(UTC)
        record = ConversationRecord(id=uuid4(), owner=owner, created_at=now, updated_at=now)
        self._conversations[record.id] = record
        return record

    def get(self, conversation_id: UUID) -> ConversationRecord | None:
        return self._conversations.get(conversation_id)


class InMemoryMessageRepository:
    """Deterministic temporary adapter; messages are isolated by conversation ID."""

    def __init__(self) -> None:
        self._messages: dict[UUID, list[MessageRecord]] = {}

    def create(self, message: MessageRecord) -> MessageRecord:
        self._messages.setdefault(message.conversation_id, []).append(message)
        return message

    def list_for_conversation(self, conversation_id: UUID) -> list[MessageRecord]:
        return list(self._messages.get(conversation_id, []))


class ChatTurnService:
    """Orchestrates one owned turn without depending on HTTP or provider SDKs."""

    def __init__(
        self,
        conversations: ConversationRepository,
        messages: MessageRepository,
        gateway: LLMGateway,
        quota_service: QuotaService,
        *,
        provider: str = "fake",
        model: str = "deterministic-v1",
    ) -> None:
        self._conversations = conversations
        self._messages = messages
        self._gateway = gateway
        self._quota_service = quota_service
        self._provider = provider
        self._model = model

    def execute(
        self,
        *,
        owner: ConversationOwner,
        request: ChatTurnRequest,
        request_id: str,
    ) -> ChatTurnResponse:
        if not request.message.strip():
            raise InvalidChatMessage()

        try:
            self._quota_service.admit_request(owner.quota_principal(), request_id=request_id)
        except (RequestQuotaExceeded, TokenQuotaExceeded, QuotaError) as error:
            raise ChatQuotaExceeded() from error

        conversation = self._load_or_create(request.conversation_id, owner)
        llm_request = LLMCompletionRequest(
            model=LLMModelIdentifier(provider=self._provider, model=self._model),
            messages=[LLMMessage(role=LLMMessageRole.USER, content=request.message)],
        )
        try:
            generated = self._gateway.complete(
                llm_request,
                quota_principal=owner.quota_principal(),
                request_id=request_id,
            )
        except LLMGatewayError as error:
            failure = ChatGenerationFailed()
            failure.error_code = error.error_code
            failure.retryable = error.retryable
            failure.status_code = {
                "LLM_INVALID_REQUEST": 422,
                "LLM_PROVIDER_TIMEOUT": 504,
                "LLM_PROVIDER_UNAVAILABLE": 503,
                "LLM_PROVIDER_RATE_LIMITED": 429,
                "LLM_QUOTA_EXCEEDED": 429,
                "LLM_PROVIDER_DISABLED": 503,
                "LLM_MODEL_UNSUPPORTED": 422,
                "LLM_RESPONSE_MALFORMED": 502,
            }.get(error.error_code, 503)
            failure.message = {
                "LLM_INVALID_REQUEST": "The chat request was rejected by the generation boundary.",
                "LLM_PROVIDER_TIMEOUT": "The generation provider timed out.",
                "LLM_PROVIDER_UNAVAILABLE": "The generation provider is unavailable.",
                "LLM_PROVIDER_RATE_LIMITED": "The generation provider rate-limited the request.",
                "LLM_QUOTA_EXCEEDED": "The token quota has been exceeded.",
                "LLM_PROVIDER_DISABLED": "The generation provider is disabled.",
                "LLM_MODEL_UNSUPPORTED": "The configured generation model is unsupported.",
                "LLM_RESPONSE_MALFORMED": "The generation provider returned an invalid response.",
            }.get(error.error_code, "The chat generation could not be completed.")
            raise failure from None

        now = datetime.now(UTC)
        user_message = self._messages.create(
            MessageRecord(
                id=uuid4(),
                conversation_id=conversation.id,
                owner=owner,
                role=ConversationMessageRole.USER,
                content=request.message,
                status=MessageStatus.COMPLETED,
                created_at=now,
            )
        )
        assistant_message = self._messages.create(
            MessageRecord(
                id=uuid4(),
                conversation_id=conversation.id,
                owner=owner,
                role=ConversationMessageRole.ASSISTANT,
                content=generated.content,
                status=MessageStatus.COMPLETED,
                usage=generated.usage,
                created_at=now,
            )
        )
        return ChatTurnResponse(
            conversation_id=conversation.id,
            user_message_id=user_message.id,
            assistant_message_id=assistant_message.id,
            assistant_content=generated.content,
            generation=SafeGenerationMetadata(
                provider=generated.provider.provider,
                model=generated.provider.model,
                finish_reason=generated.finish_reason,
                usage=generated.usage,
            ),
            request_id=request_id,
        )

    def _load_or_create(self, conversation_id: UUID | None, owner: ConversationOwner) -> ConversationRecord:
        if conversation_id is None:
            return self._conversations.create(owner)
        conversation = self._conversations.get(conversation_id)
        if conversation is None:
            raise ConversationNotFound()
        if not conversation.owner.matches(owner):
            raise ConversationOwnershipDenied()
        if conversation.status is ConversationStatus.ARCHIVED:
            raise ConversationError()
        return conversation
