from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from packages.domain.resource_connectors import ResourceConnectorRequest, ResourceConnectorError
from packages.domain.resource_source_registry import ResourceSourceRegistry

from .contracts import ErrorResponse, ResourceSearchRequest, ResourceSearchResource, ResourceSearchResponse, ResourceSourceCapabilitiesResponse
from .quota_dependencies import require_request_quota
from .request_identity import RequestIdentityContext, get_request_identity


router = APIRouter(prefix="/api/v1/resources", tags=["resources"])


def _error(request: Request, status_code: int, code: str, message: str, retryable: bool = False) -> JSONResponse:
    payload = ErrorResponse(error_code=code, message=message, request_id=request.state.request_id, retryable=retryable)
    return JSONResponse(status_code=status_code, content=payload.model_dump(mode="json"))


@router.post("/search", response_model=ResourceSearchResponse)
async def search_resources(
    request: Request,
    identity: RequestIdentityContext = Depends(get_request_identity),
    _quota=Depends(require_request_quota),
):
    if identity.is_anonymous:
        return _error(request, 403, "RESOURCE_SEARCH_AUTHENTICATED_REQUIRED", "Resource search requires an authenticated learner.")
    try:
        payload = ResourceSearchRequest.model_validate(await request.json())
    except (ValidationError, ValueError, TypeError):
        return _error(request, 422, "RESOURCE_SEARCH_INVALID_REQUEST", "The resource search request is invalid.")
    if payload.resource_type not in {None, "video"}:
        return _error(request, 422, "RESOURCE_SEARCH_UNSUPPORTED_TYPE", "This connector currently searches video resources only.")
    connector_request = ResourceConnectorRequest(
        source_identifier=payload.source or "youtube",
        search_terms=[payload.query],
        subject=payload.subject,
        learner_level=payload.level,
        language=payload.language,
        free_only=payload.free_only,
        max_results=payload.max_results,
    )
    try:
        result = request.app.state.resource_source_registry.search(connector_request, payload.source)
    except (ResourceConnectorError, KeyError, ValueError):
        return _error(request, 502, "RESOURCE_SEARCH_PROVIDER_UNAVAILABLE", "The resource provider is unavailable.", True)
    if result.failure_category == "disabled":
        return _error(request, 503, "RESOURCE_SEARCH_CONNECTOR_DISABLED", "Learning resource search is not configured.")
    if result.failure_category in {"quota_exceeded", "rate_limited"}:
        return _error(request, 429, f"RESOURCE_SEARCH_{result.failure_category.upper()}", "The resource provider rate limit was reached.", True)
    if result.failure_category in {"timeout", "network_failure", "provider_unavailable"}:
        return _error(request, 503, "RESOURCE_SEARCH_PROVIDER_UNAVAILABLE", "The resource provider is temporarily unavailable.", True)
    if result.failure_category in {"invalid_input", "malformed_response", "response_too_large"}:
        return _error(request, 502, "RESOURCE_SEARCH_INVALID_PROVIDER_RESPONSE", "The resource provider response could not be used.", False)
    resources = [
        ResourceSearchResource(
            title=record.title,
            provider=record.provider,
            canonical_url=record.canonical_url,
            resource_type=record.resource_type,
            instructor_or_channel=record.instructor_or_author,
            description=record.description,
            free_access_evidence=record.free_access_evidence,
            verification_status=record.verification_status,
            embed_eligibility=record.embed_eligibility,
            source_attribution=record.source_attribution,
            source_name=record.source_identifier,
            embed_url=record.embed_url,
        )
        for record in result.resources
    ]
    return ResourceSearchResponse(resources=resources, connector_state=result.state, request_id=request.state.request_id)


@router.get("/capabilities", response_model=ResourceSourceCapabilitiesResponse)
async def resource_source_capabilities(request: Request, _identity: RequestIdentityContext = Depends(get_request_identity)):
    return ResourceSourceCapabilitiesResponse(
        sources=request.app.state.resource_source_registry.capabilities(),
        request_id=request.state.request_id,
    )
