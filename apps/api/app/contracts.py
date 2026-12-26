from __future__ import annotations

from datetime import datetime
from urllib.parse import urlsplit
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from packages.domain.conversation import normalize_conversation_title
from packages.domain.profile import normalize_profile_list, normalize_profile_text
from packages.domain.resource_connectors import FreeAccessEvidence, ResourceConnectorRecord
from packages.domain.resource_source_registry import ResourceSourceCapability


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


class RuntimeCapability(ContractModel):
    name: Literal["native", "anythingllm", "hybrid", "educational_tree"]
    display_label: Annotated[str, StringConstraints(min_length=1, max_length=64)]
    configured: bool
    enabled: bool
    available: bool
    default: bool
    reason: Literal[
        "not_configured",
        "incomplete_configuration",
        "invalid_configuration",
        "not_implemented",
    ] | None = None


class RuntimeCapabilitiesResponse(ContractModel):
    runtimes: list[RuntimeCapability] = Field(min_length=1, max_length=4)
    request_id: RequestId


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
    display_name: str | None = Field(default=None, max_length=120)
    avatar_url: str | None = Field(default=None, max_length=2048)
    usage_type: Literal["personal", "team"] = "personal"
    role: Literal["student", "developer", "researcher", "teacher", "other"] = "student"
    field: Literal["development", "data", "ai", "cybersecurity", "web", "backend", "other"] = "other"
    current_level: Literal["beginner", "intermediate", "advanced", "unknown"] = "unknown"
    subjects: list[str] = Field(default_factory=list, max_length=10)
    learning_goals: list[str] = Field(default_factory=list, max_length=5)
    preferred_language: str = Field(default="en", min_length=2, max_length=32)
    explanation_style: Literal["clear", "conversational", "technical", "socratic", "concise"] = "clear"
    available_study_time_minutes: int | None = Field(default=None, ge=0, le=1_440)
    learning_preferences: list[str] = Field(default_factory=list, max_length=8)
    onboarding_completed: bool = False
    created_at: datetime
    updated_at: datetime


class ProfileUpdateRequest(ContractModel):
    display_name: str | None = Field(default=None, max_length=120)
    avatar_url: str | None = Field(default=None, max_length=2048)
    usage_type: Literal["personal", "team"] | None = None
    role: Literal["student", "developer", "researcher", "teacher", "other"] | None = None
    field: Literal["development", "data", "ai", "cybersecurity", "web", "backend", "other"] | None = None
    current_level: Literal["beginner", "intermediate", "advanced", "unknown"] | None = None
    subjects: list[str] | None = Field(default=None, max_length=10)
    learning_goals: list[str] | None = Field(default=None, max_length=5)
    preferred_language: str | None = Field(default=None, min_length=2, max_length=32)
    explanation_style: Literal["clear", "conversational", "technical", "socratic", "concise"] | None = None
    available_study_time_minutes: int | None = Field(default=None, ge=0, le=1_440)
    learning_preferences: list[str] | None = Field(default=None, max_length=8)
    onboarding_completed: bool | None = None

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

    @field_validator("subjects")
    @classmethod
    def validate_subjects(cls, value: list[str] | None) -> list[str] | None:
        return None if value is None else normalize_profile_list(value, max_items=10, max_length=64)

    @field_validator("learning_goals")
    @classmethod
    def validate_learning_goals(cls, value: list[str] | None) -> list[str] | None:
        return None if value is None else normalize_profile_list(value, max_items=5, max_length=240)

    @field_validator("learning_preferences")
    @classmethod
    def validate_learning_preferences(cls, value: list[str] | None) -> list[str] | None:
        return None if value is None else normalize_profile_list(value, max_items=8, max_length=64)

    @field_validator("preferred_language")
    @classmethod
    def validate_language(cls, value: str | None) -> str | None:
        return None if value is None else normalize_profile_text(value, max_length=32).casefold() or "en"


class CommunicationPreferencesResponse(ContractModel):
    newsletter_opt_in: bool = False
    learning_updates_opt_in: bool = False
    product_updates_opt_in: bool = False
    preferred_language: str = Field(default="en", min_length=2, max_length=32)
    update_frequency: Literal["weekly", "monthly"] = "monthly"
    consent_updated_at: datetime | None = None
    updated_at: datetime


class CommunicationPreferencesUpdateRequest(ContractModel):
    newsletter_opt_in: bool | None = None
    learning_updates_opt_in: bool | None = None
    product_updates_opt_in: bool | None = None
    preferred_language: str | None = Field(default=None, min_length=2, max_length=32)
    update_frequency: Literal["weekly", "monthly"] | None = None

    @field_validator("preferred_language")
    @classmethod
    def validate_preferred_language(cls, value: str | None) -> str | None:
        return None if value is None else normalize_profile_text(value, max_length=32).casefold() or "en"


class RoadmapProgressResponse(ContractModel):
    roadmap_id: str = Field(min_length=1, max_length=64)
    node_id: str = Field(min_length=1, max_length=64)
    status: Literal["not_started", "studying", "completed", "needs_review"]
    confidence_level: Literal["low", "medium", "high"] | None = None
    private_note: str | None = Field(default=None, max_length=500)
    started_at: datetime | None = None
    completed_at: datetime | None = None
    updated_at: datetime


class RoadmapProgressListResponse(ContractModel):
    roadmap_id: str = Field(min_length=1, max_length=64)
    progress: list[RoadmapProgressResponse] = Field(max_length=100)
    request_id: RequestId


class RoadmapProgressUpdateRequest(ContractModel):
    status: Literal["not_started", "studying", "completed", "needs_review"] = "not_started"
    confidence_level: Literal["low", "medium", "high"] | None = None
    private_note: str | None = Field(default=None, max_length=500)

    @field_validator("private_note")
    @classmethod
    def normalize_private_note(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = " ".join(value.split()).strip()
        if not normalized:
            return None
        return normalized


class RoadmapProgressResetResponse(ContractModel):
    status: Literal["reset"]
    roadmap_id: str = Field(min_length=1, max_length=64)
    node_id: str = Field(min_length=1, max_length=64)
    request_id: RequestId


class PersonalizedRoadmapRequest(ContractModel):
    selected_subject: str | None = Field(default=None, max_length=80)
    learning_goal: str | None = Field(default=None, max_length=240)
    available_time_minutes: int | None = Field(default=None, ge=0, le=1_440)
    free_only: bool = True


class PersonalizedRoadmapResponse(ContractModel):
    roadmap: dict[str, object]
    request_id: RequestId


class ResourceSearchRequest(ContractModel):
    query: str = Field(min_length=1, max_length=240)
    subject: str | None = Field(default=None, max_length=128)
    level: str | None = Field(default=None, max_length=64)
    language: str = Field(default="en", min_length=2, max_length=32)
    resource_type: Literal["course", "documentation", "lecture", "tutorial", "video", "exercise", "book", "other"] | None = None
    source: Literal["youtube", "official_documentation", "university_open_course", "learning_platform"] | None = None
    free_only: bool = True
    max_results: int = Field(default=5, ge=1, le=20)

    @field_validator("query", "subject", "level", "language")
    @classmethod
    def normalize_search_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = " ".join(value.split()).strip()
        if not normalized:
            raise ValueError("search text must contain characters")
        return normalized


class ResourceSearchResponse(ContractModel):
    resources: list["ResourceSearchResource"]
    connector_state: Literal["disabled", "configured", "unavailable", "rate_limited", "verified", "failed"]
    request_id: RequestId


class ResourceSourceCapabilitiesResponse(ContractModel):
    sources: list[ResourceSourceCapability] = Field(min_length=1, max_length=4)
    request_id: RequestId


class SavedLearningResourceCreateRequest(ContractModel):
    title: Annotated[str, StringConstraints(min_length=1, max_length=240)]
    provider: Annotated[str, StringConstraints(min_length=1, max_length=96)]
    canonical_url: Annotated[str, StringConstraints(min_length=1, max_length=2_048)]
    resource_type: Literal["course", "documentation", "lecture", "tutorial", "video", "exercise", "book", "other"]
    subject: Annotated[str, StringConstraints(max_length=128)] | None = None
    level: Annotated[str, StringConstraints(max_length=64)] | None = None
    language: Annotated[str, StringConstraints(min_length=2, max_length=32)] = "en"
    instructor_or_author: Annotated[str, StringConstraints(max_length=160)] | None = None
    description: Annotated[str, StringConstraints(min_length=1, max_length=500)]
    free_access_evidence: FreeAccessEvidence | None = None
    verification_status: Literal["verified", "partially_verified"]
    source_attribution: Annotated[str, StringConstraints(min_length=1, max_length=160)]
    embed_eligibility: Literal["allowed", "not_allowed", "unknown"] = "unknown"
    embed_url: Annotated[str, StringConstraints(max_length=2_048)] | None = None
    roadmap_node_id: Annotated[str, StringConstraints(max_length=64)] | None = None
    private_note: Annotated[str, StringConstraints(max_length=500)] | None = None
    private_label: Annotated[str, StringConstraints(max_length=64)] | None = None


class SavedLearningResourceUpdateRequest(ContractModel):
    private_note: Annotated[str, StringConstraints(max_length=500)] | None = None
    roadmap_node_id: Annotated[str, StringConstraints(max_length=64)] | None = None
    private_label: Annotated[str, StringConstraints(max_length=64)] | None = None


class SavedLearningResourceResponse(ContractModel):
    id: UuidString
    title: Annotated[str, StringConstraints(min_length=1, max_length=240)]
    provider: Annotated[str, StringConstraints(min_length=1, max_length=96)]
    canonical_url: Annotated[str, StringConstraints(min_length=1, max_length=2_048)]
    resource_type: Literal["course", "documentation", "lecture", "tutorial", "video", "exercise", "book", "other"]
    subject: Annotated[str, StringConstraints(max_length=128)] | None = None
    level: Annotated[str, StringConstraints(max_length=64)] | None = None
    language: Annotated[str, StringConstraints(min_length=2, max_length=32)]
    instructor_or_author: Annotated[str, StringConstraints(max_length=160)] | None = None
    description: Annotated[str, StringConstraints(min_length=1, max_length=500)]
    free_access_evidence: FreeAccessEvidence
    verification_status: Literal["verified", "partially_verified"]
    source_attribution: Annotated[str, StringConstraints(min_length=1, max_length=160)]
    embed_eligibility: Literal["allowed", "not_allowed", "unknown"]
    embed_url: Annotated[str, StringConstraints(max_length=2_048)] | None = None
    roadmap_node_id: Annotated[str, StringConstraints(max_length=64)] | None = None
    private_note: Annotated[str, StringConstraints(max_length=500)] | None = None
    private_label: Annotated[str, StringConstraints(max_length=64)] | None = None
    saved_at: datetime
    updated_at: datetime
    request_id: RequestId


class SavedLearningResourceListResponse(ContractModel):
    resources: list[SavedLearningResourceResponse] = Field(max_length=100)
    request_id: RequestId


class ResourceSearchResource(ContractModel):
    title: Annotated[str, StringConstraints(min_length=1, max_length=240)]
    provider: Annotated[str, StringConstraints(min_length=1, max_length=96)]
    canonical_url: Annotated[str, StringConstraints(min_length=1, max_length=2_048)]
    resource_type: Literal["course", "documentation", "lecture", "tutorial", "video", "exercise", "book", "other"]
    instructor_or_channel: Annotated[str, StringConstraints(min_length=1, max_length=160)] | None = None
    description: Annotated[str, StringConstraints(min_length=1, max_length=500)]
    free_access_evidence: FreeAccessEvidence | None = None
    verification_status: Literal["verified", "partially_verified", "unavailable"]
    embed_eligibility: Literal["allowed", "not_allowed", "unknown"]
    source_attribution: Annotated[str, StringConstraints(min_length=1, max_length=160)]
    source_name: Literal["youtube", "official_documentation", "university_open_course", "learning_platform"]
    embed_url: Annotated[str, StringConstraints(min_length=1, max_length=2_048)] | None = None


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
