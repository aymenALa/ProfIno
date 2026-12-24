from __future__ import annotations

from datetime import datetime
from urllib.parse import urlsplit
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from packages.domain.conversation import normalize_conversation_title


UuidString = Annotated[
    str,
    StringConstraints(
        pattern=r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[1-8][0-9a-fA-F]{3}-[89abAB][0-9a-fA-F]{3}-[0-9a-fA-F]{12}$"
    ),
]
UserId = UuidString
PrincipalId = UuidString
AnonymousSessionId = UuidString
WorkspaceId = UuidString
ConversationId = UuidString
DocumentId = UuidString
MessageId = UuidString
TraceId = UuidString
RequestId = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9._:-]{1,128}$")]
ProviderRequestId = Annotated[str, StringConstraints(min_length=1, max_length=256)]


class ContractModel(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class AnonymousPrincipal(ContractModel):
    principal_type: Literal["anonymous"]
    principal_id: UuidString
    session_id: UuidString


class AuthenticatedPrincipal(ContractModel):
    principal_type: Literal["authenticated"]
    principal_id: UuidString
    user_id: UuidString


class ServicePrincipal(ContractModel):
    principal_type: Literal["service"]
    principal_id: UuidString
    service_name: Annotated[str, StringConstraints(min_length=1, max_length=128)]


class AdministratorPrincipal(ContractModel):
    principal_type: Literal["administrator"]
    principal_id: UuidString
    operator_id: UuidString
    role: Annotated[str, StringConstraints(min_length=1, max_length=64)]


Principal = Annotated[
    AnonymousPrincipal | AuthenticatedPrincipal | ServicePrincipal | AdministratorPrincipal,
    Field(discriminator="principal_type"),
]


class AnonymousSessionScope(ContractModel):
    scope_type: Literal["anonymous_session"]
    principal_id: UuidString
    session_id: UuidString


class PersonalUserScope(ContractModel):
    scope_type: Literal["personal_user"]
    user_id: UuidString


class WorkspaceScope(ContractModel):
    scope_type: Literal["workspace"]
    workspace_id: UuidString
    user_id: UuidString | None = None


class SharedResourceScope(ContractModel):
    scope_type: Literal["shared_resource"]
    workspace_id: UuidString
    resource_id: UuidString
    owner_id: UuidString | None = None


class ServiceOperatorScope(ContractModel):
    scope_type: Literal["service_operator"]
    principal_id: UuidString


ResourceScope = Annotated[
    AnonymousSessionScope
    | PersonalUserScope
    | WorkspaceScope
    | SharedResourceScope
    | ServiceOperatorScope,
    Field(discriminator="scope_type"),
]


class AuthorizationContext(ContractModel):
    principal: Principal
    principal_id: UuidString | None = None
    session_id: UuidString | None = None
    user_id: UuidString | None = None
    workspace_id: UuidString | None = None
    role: str | None = None
    request_id: RequestId
    action: Annotated[str, StringConstraints(min_length=1, max_length=128)]


class FieldError(ContractModel):
    field: Annotated[str, StringConstraints(min_length=1, max_length=128)]
    message: Annotated[str, StringConstraints(min_length=1, max_length=512)]


class ErrorResponse(ContractModel):
    error_code: Annotated[str, StringConstraints(pattern=r"^[A-Z][A-Z0-9_.-]{2,63}$")]
    message: Annotated[str, StringConstraints(min_length=1, max_length=1024)]
    request_id: RequestId
    retryable: bool
    field_errors: list[FieldError] = Field(default_factory=list)
    documentation_url: str | None = None
    timestamp: datetime | None = None


class Pagination(ContractModel):
    next_cursor: str | None = None
    has_more: bool | None = None


class ResponseMetadata(ContractModel):
    request_id: RequestId
    api_version: Annotated[str, StringConstraints(pattern=r"^v[0-9]+$")]
    pagination: Pagination | None = None
    warnings: list[Annotated[str, StringConstraints(max_length=512)]] = Field(default_factory=list)
    deprecation: str | None = None


class HealthResponse(ContractModel):
    status: Literal["ok"]
    service: Literal["profino-api"]
    request_id: RequestId


class ReadyResponse(ContractModel):
    status: Literal["ready"]
    service: Literal["profino-api"]
    request_id: RequestId
    checks: dict[str, Literal["ok", "not_configured"]]


class AnonymousSessionResponse(ContractModel):
    principal_type: Literal["anonymous", "authenticated"]
    status: Literal["active", "expired", "revoked"]
    created_at: datetime
    expires_at: datetime
    revoked_at: datetime | None = None
    request_id: RequestId
    user_id: UuidString | None = None
    is_anonymous: bool | None = None


class SessionRevocationResponse(ContractModel):
    status: Literal["revoked"]
    request_id: RequestId


class ProfileResponse(ContractModel):
    id: UserId
    display_name: str | None = Field(default=None, max_length=120)
    avatar_url: str | None = Field(default=None, max_length=2048)
    created_at: datetime
    updated_at: datetime


class ProfileUpdateRequest(ContractModel):
    display_name: str | None = Field(default=None, max_length=120)
    avatar_url: str | None = Field(default=None, max_length=2048)

    @field_validator("display_name")
    @classmethod
    def validate_display_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        if not normalized:
            raise ValueError("display_name must contain non-whitespace characters")
        return normalized

    @field_validator("avatar_url")
    @classmethod
    def validate_avatar_url(cls, value: str | None) -> str | None:
        if value is None:
            return None
        parsed = urlsplit(value)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ValueError("avatar_url must be an absolute http or https URL")
        if parsed.username or parsed.password:
            raise ValueError("avatar_url must not contain credentials")
        return value


class DocumentResponse(ContractModel):
    id: DocumentId
    original_filename: Annotated[str, StringConstraints(min_length=1, max_length=255)]
    content_type: Annotated[str, StringConstraints(min_length=1, max_length=255)]
    size_bytes: int = Field(ge=0, le=100 * 1024 * 1024)
    checksum_sha256: Annotated[str, StringConstraints(pattern=r"^[0-9a-fA-F]{64}$")]
    status: Literal["uploaded", "processing", "ready", "failed", "deleted"]
    created_at: datetime
    request_id: RequestId


class DocumentListItem(ContractModel):
    id: DocumentId
    original_filename: Annotated[str, StringConstraints(min_length=1, max_length=255)]
    content_type: Annotated[str, StringConstraints(min_length=1, max_length=255)]
    size_bytes: int = Field(ge=0, le=100 * 1024 * 1024)
    checksum_sha256: Annotated[str, StringConstraints(pattern=r"^[0-9a-fA-F]{64}$")]
    status: Literal["uploaded", "processing", "ready", "failed", "deleted"]
    source_type: Literal["upload", "import"]
    page_count: int | None = Field(default=None, ge=1, le=100_000)
    created_at: datetime
    updated_at: datetime
    expires_at: datetime | None = None


class DocumentListResponse(ContractModel):
    documents: list[DocumentListItem]
    limit: int = Field(ge=1, le=100)
    request_id: RequestId


class IndexingResponse(ContractModel):
    document_id: DocumentId
    status: Literal["ready"]
    chunk_count: int = Field(ge=0)
    embedded_count: int = Field(ge=0)
    embedding_model: Annotated[str, StringConstraints(min_length=1, max_length=128)]
    embedding_dimension: int = Field(gt=0)
    started_at: datetime
    completed_at: datetime
    request_id: RequestId


class ConversationMetadataResponse(ContractModel):
    id: UuidString
    title: str | None = Field(default=None, max_length=200)
    status: Literal["active", "archived"]
    created_at: datetime
    updated_at: datetime
    expires_at: datetime | None = None
    metadata: dict[str, object] = Field(default_factory=dict)


class ConversationMessageResponse(ContractModel):
    id: UuidString
    conversation_id: UuidString
    role: Literal["system", "user", "assistant", "tool"]
    content: str = Field(min_length=1, max_length=32_000)
    status: Literal["pending", "completed", "failed"]
    input_tokens: int | None = Field(default=None, ge=0)
    output_tokens: int | None = Field(default=None, ge=0)
    created_at: datetime
    metadata: dict[str, object] = Field(default_factory=dict)


class ConversationHistoryResponse(ContractModel):
    conversation: ConversationMetadataResponse
    messages: list[ConversationMessageResponse]
    request_id: RequestId


class ConversationRenameRequest(ContractModel):
    title: str = Field(min_length=1, max_length=200)

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str) -> str:
        normalized = normalize_conversation_title(value)
        if len(normalized) > 80:
            raise ValueError("title exceeds the maximum length")
        return normalized


class ConversationListItem(ContractModel):
    id: UuidString
    title: Annotated[str, StringConstraints(min_length=1, max_length=80)]
    status: Literal["active", "archived"]
    created_at: datetime
    updated_at: datetime
    expires_at: datetime | None = None


class ConversationListResponse(ContractModel):
    conversations: list[ConversationListItem]
    limit: int = Field(ge=1, le=50)
    request_id: RequestId


class ConversationDeletionResponse(ContractModel):
    status: Literal["deleted"]
    conversation_id: UuidString
    request_id: RequestId
