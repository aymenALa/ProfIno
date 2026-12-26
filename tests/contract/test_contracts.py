from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import pytest
from pydantic import TypeAdapter, ValidationError

from apps.api.app.contracts import (
    AnonymousPrincipal,
    AnonymousSessionScope,
    AuthenticatedPrincipal,
    AuthorizationContext,
    ErrorResponse,
    FieldError,
    HealthResponse,
    Principal,
    ReadyResponse,
    RuntimeCapability,
    RuntimeCapabilitiesResponse,
    ResourceScope,
    ResponseMetadata,
    ServicePrincipal,
    UuidString,
    WorkspaceScope,
)


def test_identifier_formats_accept_uuid_and_reject_invalid_values() -> None:
    identifier = str(uuid4())

    assert TypeAdapter(UuidString).validate_python(identifier) == identifier
    with pytest.raises(ValidationError):
        TypeAdapter(UuidString).validate_python("not-a-uuid")


def test_principal_serialization_is_typed_and_secret_free() -> None:
    principal = AnonymousPrincipal(
        principal_type="anonymous",
        principal_id=str(uuid4()),
        session_id=str(uuid4()),
    )

    serialized = principal.model_dump(mode="json")

    assert serialized["principal_type"] == "anonymous"
    assert set(serialized) == {"principal_type", "principal_id", "session_id"}
    with pytest.raises(ValidationError):
        AnonymousPrincipal(**serialized, service_role_key="must-be-rejected")


def test_authenticated_and_service_principals_serialize_without_credentials() -> None:
    authenticated = AuthenticatedPrincipal(
        principal_type="authenticated",
        principal_id=str(uuid4()),
        user_id=str(uuid4()),
    )
    service = ServicePrincipal(
        principal_type="service",
        principal_id=str(uuid4()),
        service_name="test-worker",
    )

    assert authenticated.model_dump(mode="json")["principal_type"] == "authenticated"
    assert service.model_dump(mode="json")["principal_type"] == "service"
    assert "access_token" not in service.model_dump(mode="json")


def test_resource_scope_and_authorization_context_serialization() -> None:
    principal_id = str(uuid4())
    session_id = str(uuid4())
    scope = AnonymousSessionScope(
        scope_type="anonymous_session",
        principal_id=principal_id,
        session_id=session_id,
    )
    context = AuthorizationContext(
        principal=AnonymousPrincipal(
            principal_type="anonymous",
            principal_id=principal_id,
            session_id=session_id,
        ),
        request_id="request-123",
        action="conversation.read",
    )

    assert TypeAdapter(ResourceScope).validate_python(scope.model_dump()) == scope
    assert context.model_dump(mode="json")["action"] == "conversation.read"
    assert context.model_dump(mode="json")["request_id"] == "request-123"


def test_workspace_scope_is_explicitly_tenant_scoped() -> None:
    scope = WorkspaceScope(
        scope_type="workspace",
        workspace_id=str(uuid4()),
        user_id=str(uuid4()),
    )

    assert scope.model_dump(mode="json")["scope_type"] == "workspace"
    assert "workspace_id" in scope.model_dump(mode="json")


def test_error_serialization_is_safe_and_stable() -> None:
    error = ErrorResponse(
        error_code="VALIDATION_ERROR",
        message="The request is invalid.",
        request_id="request-123",
        retryable=False,
        field_errors=[FieldError(field="name", message="This field is required.")],
        timestamp=datetime(2026, 1, 1, tzinfo=timezone.utc),
    )

    serialized = error.model_dump_json()
    payload = json.loads(serialized)

    assert payload["error_code"] == "VALIDATION_ERROR"
    assert "stack_trace" not in payload
    assert "database_password" not in payload
    assert "internal_path" not in payload
    assert "request-123" in serialized
    with pytest.raises(ValidationError):
        ErrorResponse(
            error_code="VALIDATION_ERROR",
            message="safe",
            request_id="request-123",
            retryable=False,
            stack_trace="must-be-rejected",
        )


def test_response_metadata_serialization_is_stable() -> None:
    metadata = ResponseMetadata(
        request_id="request-123",
        api_version="v1",
        warnings=["Example warning"],
    )

    assert metadata.model_dump(mode="json") == {
        "request_id": "request-123",
        "api_version": "v1",
        "pagination": None,
        "warnings": ["Example warning"],
        "deprecation": None,
    }


def test_health_and_readiness_contracts_match_existing_shapes() -> None:
    health = HealthResponse(status="ok", service="profino-api", request_id="request-123")
    ready = ReadyResponse(
        status="ready",
        service="profino-api",
        request_id="request-123",
        checks={"application": "ok", "external_dependencies": "not_configured"},
    )

    assert health.model_dump(mode="json") == {
        "status": "ok",
        "service": "profino-api",
        "request_id": "request-123",
    }
    assert ready.model_dump(mode="json")["status"] == "ready"
    assert ready.model_dump(mode="json")["checks"]["application"] == "ok"


def test_runtime_capability_contract_is_safe_and_bounded() -> None:
    response = RuntimeCapabilitiesResponse(
        runtimes=[
            RuntimeCapability(
                name="native",
                display_label="ProfIno Native",
                configured=True,
                enabled=True,
                available=True,
                default=True,
            )
        ],
        request_id="request-123",
    )
    payload = response.model_dump_json()
    assert "api_key" not in payload
    assert "workspace_slug" not in payload
    assert "endpoint" not in payload


def test_canonical_schema_contains_all_contract_categories() -> None:
    schema_path = Path(__file__).resolve().parents[2] / "packages/contracts/schemas/contracts.v1.json"
    schema = json.loads(schema_path.read_text(encoding="utf-8"))

    definitions = schema["$defs"]
    for name in (
        "UserId",
        "ConversationId",
        "ErrorResponse",
        "ResourceScope",
        "AuthorizationContext",
        "HealthResponse",
        "ReadyResponse",
        "RuntimeCapability",
        "RuntimeCapabilitiesResponse",
        "AnonymousSessionResponse",
        "SessionRevocationResponse",
        "ProfileResponse",
        "ProfileUpdateRequest",
        "CommunicationPreferencesResponse",
        "CommunicationPreferencesUpdateRequest",
        "QuotaStatus",
        "QuotaDecision",
        "QuotaReservation",
        "QuotaUsage",
        "RetryMetadata",
        "LLMMessageRole",
        "LLMFinishReason",
        "LLMModelIdentifier",
        "LLMMessage",
        "LLMGenerationParameters",
        "LLMCompletionRequest",
        "LLMUsage",
        "LLMProviderMetadata",
        "LLMCompletionResponse",
        "ConversationStatus",
        "ConversationMessageRole",
        "MessageStatus",
        "ConversationOwner",
        "ChatTurnRequest",
        "SafeGenerationMetadata",
        "ChatTurnResponse",
        "ConversationMetadataResponse",
        "ConversationMessageResponse",
        "ConversationDeletionResponse",
        "ConversationHistoryResponse",
        "ResourceSearchRequest",
        "ResourceSearchResource",
        "ResourceSearchResponse",
        "ResourceSourceCapability",
        "ResourceSourceCapabilitiesResponse",
        "SavedLearningResourceCreateRequest",
        "SavedLearningResourceUpdateRequest",
        "SavedLearningResourceResponse",
        "SavedLearningResourceListResponse",
    ):
        assert name in definitions
