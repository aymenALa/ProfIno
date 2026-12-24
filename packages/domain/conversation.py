from __future__ import annotations

from datetime import datetime, timezone
from enum import StrEnum
import re
from typing import Protocol
import unicodedata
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
CONVERSATION_TITLE_MAX_LENGTH = 80
DEFAULT_CONVERSATION_TITLE = "New conversation"


def derive_conversation_title(message: str | None) -> str:
    """Create a deterministic display label without calling an AI provider."""
    if not message:
        return DEFAULT_CONVERSATION_TITLE
    try:
        normalized = normalize_conversation_title(message)
    except ValueError:
        return DEFAULT_CONVERSATION_TITLE
    return normalized[:CONVERSATION_TITLE_MAX_LENGTH].rstrip()


def normalize_conversation_title(title: str) -> str:
    normalized = unicodedata.normalize("NFKC", title)
    normalized = "".join(character for character in normalized if unicodedata.category(character) != "Cc")
    normalized = re.sub(r"\s+", " ", normalized).strip()
    if not normalized:
        raise ValueError("Conversation title must contain non-whitespace characters.")
    return normalized


def conversation_display_title(conversation: ConversationRecord) -> str:
    return derive_conversation_title(conversation.title)


class ConversationStatus(StrEnum):
    ACTIVE = "active"
    ARCHIVED = "archived"


class ConversationMessageRole(StrEnum):
    SYSTEM = "system"
    USER = "user"
    ASSISTANT = "assistant"
    TOOL = "tool"


class MessageStatus(StrEnum):
    PENDING = "pending"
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
    title: str | None = Field(default=None, max_length=200)
    status: ConversationStatus = ConversationStatus.ACTIVE
    created_at: datetime
    updated_at: datetime
    expires_at: datetime | None = None
    metadata: dict[str, object] = Field(default_factory=dict)


class MessageRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    conversation_id: UUID
    owner: ConversationOwner
    role: ConversationMessageRole
    content: str = Field(min_length=1, max_length=32_000)
    status: MessageStatus
    input_tokens: int | None = Field(default=None, ge=0)
    output_tokens: int | None = Field(default=None, ge=0)
    usage: LLMUsage | None = None
    created_at: datetime
    metadata: dict[str, object] = Field(default_factory=dict)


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


class ConversationHistoryResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    conversation: ConversationRecord
    messages: list[MessageRecord]
    request_id: str = Field(min_length=1, max_length=128)


class ConversationDeletionResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: str = Field(pattern="^deleted$")
    conversation_id: UUID
    request_id: str = Field(min_length=1, max_length=128)


class ConversationError(Exception):
    status_code = 500
    error_code = "CONVERSATION_ERROR"
    message = "The conversation could not be processed."
    retryable = False


class PersistenceProviderUnavailable(ConversationError):
    status_code = 503
    error_code = "PERSISTENCE_BACKEND_UNAVAILABLE"
    message = "The persistence backend is unavailable."
    retryable = True


class PersistenceProviderTimeout(ConversationError):
    status_code = 504
    error_code = "PERSISTENCE_BACKEND_TIMEOUT"
    message = "The persistence backend timed out."
    retryable = True


class MessagePersistenceFailed(ConversationError):
    status_code = 503
    error_code = "MESSAGE_PERSISTENCE_FAILED"
    message = "The message could not be persisted."
    retryable = True


class InvalidPersistenceConfiguration(ConversationError):
    status_code = 500
    error_code = "PERSISTENCE_CONFIGURATION_INVALID"
    message = "The persistence configuration is invalid."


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


class InvalidConversationTitle(ConversationError):
    status_code = 422
    error_code = "CONVERSATION_TITLE_INVALID"
    message = "The conversation title is invalid."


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
    def create(
        self,
        owner: ConversationOwner,
        *,
        title: str | None = None,
        expires_at: datetime | None = None,
        metadata: dict[str, object] | None = None,
        access_token: str | None = None,
    ) -> ConversationRecord: ...

    def get(
        self,
        conversation_id: UUID,
        *,
        owner: ConversationOwner,
        access_token: str | None = None,
    ) -> ConversationRecord | None: ...

    def list_owned(
        self,
        owner: ConversationOwner,
        *,
        limit: int,
        access_token: str | None = None,
    ) -> list[ConversationRecord]: ...

    def update_title(
        self,
        conversation_id: UUID,
        *,
        owner: ConversationOwner,
        title: str,
        access_token: str | None = None,
    ) -> ConversationRecord: ...

    def delete(
        self,
        conversation_id: UUID,
        *,
        owner: ConversationOwner,
        access_token: str | None = None,
    ) -> None: ...


class MessageRepository(Protocol):
    def create(self, message: MessageRecord, *, access_token: str | None = None) -> MessageRecord: ...

    def list_for_conversation(
        self,
        conversation_id: UUID,
        *,
        owner: ConversationOwner,
        access_token: str | None = None,
    ) -> list[MessageRecord]: ...

    def delete_for_conversation(
        self,
        conversation_id: UUID,
        *,
        owner: ConversationOwner,
        access_token: str | None = None,
    ) -> None: ...


class InMemoryConversationRepository:
    """Deterministic temporary adapter; future persistence can replace this port."""

    def __init__(self) -> None:
        self._conversations: dict[UUID, ConversationRecord] = {}

    def create(
        self,
        owner: ConversationOwner,
        *,
        title: str | None = None,
        expires_at: datetime | None = None,
        metadata: dict[str, object] | None = None,
        access_token: str | None = None,
    ) -> ConversationRecord:
        now = datetime.now(UTC)
        record = ConversationRecord(
            id=uuid4(),
            owner=owner,
            title=title,
            created_at=now,
            updated_at=now,
            expires_at=expires_at,
            metadata=metadata or {},
        )
        self._conversations[record.id] = record
        return record

    def get(
        self,
        conversation_id: UUID,
        *,
        owner: ConversationOwner,
        access_token: str | None = None,
    ) -> ConversationRecord | None:
        return self._conversations.get(conversation_id)

    def list_owned(
        self,
        owner: ConversationOwner,
        *,
        limit: int,
        access_token: str | None = None,
    ) -> list[ConversationRecord]:
        now = datetime.now(UTC)
        owned = [
            conversation
            for conversation in self._conversations.values()
            if conversation.owner.matches(owner)
            and (conversation.expires_at is None or conversation.expires_at > now)
        ]
        return sorted(owned, key=lambda conversation: (conversation.updated_at, conversation.created_at, conversation.id), reverse=True)[:limit]

    def update_title(
        self,
        conversation_id: UUID,
        *,
        owner: ConversationOwner,
        title: str,
        access_token: str | None = None,
    ) -> ConversationRecord:
        record = self._conversations.get(conversation_id)
        if record is None:
            raise ConversationNotFound()
        if not record.owner.matches(owner):
            raise ConversationOwnershipDenied()
        updated = record.model_copy(update={"title": title, "updated_at": datetime.now(UTC)})
        self._conversations[conversation_id] = updated
        return updated

    def delete(
        self,
        conversation_id: UUID,
        *,
        owner: ConversationOwner,
        access_token: str | None = None,
    ) -> None:
        record = self._conversations.get(conversation_id)
        if record is None:
            raise ConversationNotFound()
        if not record.owner.matches(owner):
            raise ConversationOwnershipDenied()
        del self._conversations[conversation_id]


class InMemoryMessageRepository:
    """Deterministic temporary adapter; messages are isolated by conversation ID."""

    def __init__(self) -> None:
        self._messages: dict[UUID, list[MessageRecord]] = {}

    def create(self, message: MessageRecord, *, access_token: str | None = None) -> MessageRecord:
        self._messages.setdefault(message.conversation_id, []).append(message)
        return message

    def list_for_conversation(
        self,
        conversation_id: UUID,
        *,
        owner: ConversationOwner,
        access_token: str | None = None,
    ) -> list[MessageRecord]:
        return list(self._messages.get(conversation_id, []))

    def delete_for_conversation(
        self,
        conversation_id: UUID,
        *,
        owner: ConversationOwner,
        access_token: str | None = None,
    ) -> None:
        self._messages.pop(conversation_id, None)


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
        access_token: str | None = None,
    ) -> ChatTurnResponse:
        if not request.message.strip():
            raise InvalidChatMessage()

        try:
            self._quota_service.admit_request(owner.quota_principal(), request_id=request_id)
        except (RequestQuotaExceeded, TokenQuotaExceeded, QuotaError) as error:
            raise ChatQuotaExceeded() from error

        conversation = self._load_or_create(
            request.conversation_id,
            owner,
            title_source=request.message,
            access_token=access_token,
        )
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
                input_tokens=generated.usage.prompt_tokens,
            ),
            access_token=access_token,
        )
        assistant_message = self._messages.create(
            MessageRecord(
                id=uuid4(),
                conversation_id=conversation.id,
                owner=owner,
                role=ConversationMessageRole.ASSISTANT,
                content=generated.content,
                status=MessageStatus.COMPLETED,
                input_tokens=generated.usage.prompt_tokens,
                output_tokens=generated.usage.completion_tokens,
                usage=generated.usage,
                created_at=now,
            ),
            access_token=access_token,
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

    def history(
        self,
        *,
        owner: ConversationOwner,
        conversation_id: UUID,
        request_id: str,
        access_token: str | None = None,
    ) -> ConversationHistoryResponse:
        conversation = self._conversations.get(
            conversation_id,
            owner=owner,
            access_token=access_token,
        )
        if conversation is None:
            raise ConversationNotFound()
        if not conversation.owner.matches(owner):
            raise ConversationOwnershipDenied()
        return ConversationHistoryResponse(
            conversation=conversation,
            messages=self._messages.list_for_conversation(
                conversation_id,
                owner=owner,
                access_token=access_token,
            ),
            request_id=request_id,
        )

    def list_conversations(
        self,
        *,
        owner: ConversationOwner,
        limit: int,
        request_id: str,
        access_token: str | None = None,
    ) -> list[ConversationRecord]:
        return self._conversations.list_owned(owner, limit=limit, access_token=access_token)

    def rename_conversation(
        self,
        *,
        owner: ConversationOwner,
        conversation_id: UUID,
        title: str,
        request_id: str,
        access_token: str | None = None,
    ) -> ConversationRecord:
        try:
            normalized = normalize_conversation_title(title)
        except ValueError:
            raise InvalidConversationTitle() from None
        if len(normalized) > CONVERSATION_TITLE_MAX_LENGTH:
            raise InvalidConversationTitle()
        return self._conversations.update_title(
            conversation_id,
            owner=owner,
            title=normalized,
            access_token=access_token,
        )

    def delete(
        self,
        *,
        owner: ConversationOwner,
        conversation_id: UUID,
        request_id: str,
        access_token: str | None = None,
    ) -> ConversationDeletionResponse:
        self._conversations.delete(
            conversation_id,
            owner=owner,
            access_token=access_token,
        )
        self._messages.delete_for_conversation(
            conversation_id,
            owner=owner,
            access_token=access_token,
        )
        return ConversationDeletionResponse(
            status="deleted",
            conversation_id=conversation_id,
            request_id=request_id,
        )

    def _load_or_create(
        self,
        conversation_id: UUID | None,
        owner: ConversationOwner,
        *,
        title_source: str,
        access_token: str | None = None,
    ) -> ConversationRecord:
        if conversation_id is None:
            return self._conversations.create(
                owner,
                title=derive_conversation_title(title_source),
                access_token=access_token,
            )
        conversation = self._conversations.get(
            conversation_id,
            owner=owner,
            access_token=access_token,
        )
        if conversation is None:
            raise ConversationNotFound()
        if not conversation.owner.matches(owner):
            raise ConversationOwnershipDenied()
        if conversation.status is ConversationStatus.ARCHIVED:
            raise ConversationError()
        return conversation
