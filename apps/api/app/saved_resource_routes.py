from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from packages.domain.saved_learning_resource import (
    SavedLearningResourceAnonymousForbidden,
    SavedLearningResourceDuplicate,
    SavedLearningResourceError,
    SavedLearningResourceInput,
    SavedLearningResourceNotFound,
    SavedLearningResourceProviderUnavailable,
    SavedLearningResourceService,
    SavedLearningResourceValidationError,
)

from .contracts import (
    ErrorResponse,
    SavedLearningResourceCreateRequest,
    SavedLearningResourceListResponse,
    SavedLearningResourceResponse,
    SavedLearningResourceUpdateRequest,
)
from .request_identity import RequestIdentityContext, get_request_identity, get_request_identity_access_token


router = APIRouter(prefix="/api/v1/resources/saved", tags=["saved-resources"])


def _service(request: Request) -> SavedLearningResourceService:
    return request.app.state.saved_learning_resource_service


def _error(request: Request, status: int, code: str, message: str, retryable: bool = False) -> JSONResponse:
    return JSONResponse(status_code=status, content=ErrorResponse(error_code=code, message=message, request_id=request.state.request_id, retryable=retryable).model_dump(mode="json"))


def _map_error(request: Request, error: Exception) -> JSONResponse:
    if isinstance(error, SavedLearningResourceAnonymousForbidden):
        return _error(request, 403, "SAVED_RESOURCE_ANONYMOUS_FORBIDDEN", "Saved resources require an authenticated learner.")
    if isinstance(error, SavedLearningResourceDuplicate):
        return _error(request, 409, "SAVED_RESOURCE_DUPLICATE", "This resource is already saved.")
    if isinstance(error, SavedLearningResourceNotFound):
        return _error(request, 404, "SAVED_RESOURCE_NOT_FOUND", "The saved resource was not found.")
    if isinstance(error, SavedLearningResourceValidationError):
        code = "SAVED_RESOURCE_ROADMAP_NODE_NOT_FOUND" if error.category == "roadmap_node_not_found" else "SAVED_RESOURCE_INVALID"
        return _error(request, 422, code, "The resource is not a valid approved resource projection.")
    if isinstance(error, SavedLearningResourceProviderUnavailable):
        return _error(request, 503, "SAVED_RESOURCE_PROVIDER_UNAVAILABLE", "Saved resources are temporarily unavailable.", True)
    if isinstance(error, SavedLearningResourceError):
        return _error(request, 422, "SAVED_RESOURCE_INVALID", "The saved resource request is invalid.")
    return _error(request, 500, "SAVED_RESOURCE_INTERNAL_ERROR", "The saved resource request could not be completed.", True)


def _response(record, request: Request) -> SavedLearningResourceResponse:
    return SavedLearningResourceResponse(**record.model_dump(mode="json", exclude={"owner_id"}), request_id=request.state.request_id)


@router.get("", response_model=SavedLearningResourceListResponse)
def list_saved_resources(request: Request, identity: RequestIdentityContext = Depends(get_request_identity)):
    try:
        records = _service(request).list(owner_id=identity.user_id or identity.principal_id, is_anonymous=identity.is_anonymous, access_token=get_request_identity_access_token(request))
        return SavedLearningResourceListResponse(resources=[_response(record, request) for record in records], request_id=request.state.request_id)
    except Exception as error:
        return _map_error(request, error)


@router.post("", response_model=SavedLearningResourceResponse, status_code=201)
async def save_resource(request: Request, identity: RequestIdentityContext = Depends(get_request_identity)):
    try:
        payload = SavedLearningResourceCreateRequest.model_validate(await request.json())
    except (ValidationError, ValueError, TypeError):
        return _error(request, 422, "SAVED_RESOURCE_INVALID", "The saved resource request is invalid.")
    try:
        record = _service(request).save(owner_id=identity.user_id or identity.principal_id, is_anonymous=identity.is_anonymous, payload=SavedLearningResourceInput.model_validate(payload.model_dump()), access_token=get_request_identity_access_token(request))
        return _response(record, request)
    except Exception as error:
        return _map_error(request, error)


@router.patch("/{resource_id}", response_model=SavedLearningResourceResponse)
async def update_saved_resource(resource_id: UUID, request: Request, identity: RequestIdentityContext = Depends(get_request_identity)):
    try:
        payload = SavedLearningResourceUpdateRequest.model_validate(await request.json())
    except (ValidationError, ValueError, TypeError):
        return _error(request, 422, "SAVED_RESOURCE_INVALID_UPDATE", "The saved resource update is invalid.")
    try:
        record = _service(request).update(owner_id=identity.user_id or identity.principal_id, is_anonymous=identity.is_anonymous, resource_id=resource_id, changes=payload.model_dump(exclude_unset=True), access_token=get_request_identity_access_token(request))
        return _response(record, request)
    except Exception as error:
        return _map_error(request, error)


@router.delete("/{resource_id}")
def delete_saved_resource(resource_id: UUID, request: Request, identity: RequestIdentityContext = Depends(get_request_identity)):
    try:
        _service(request).remove(owner_id=identity.user_id or identity.principal_id, is_anonymous=identity.is_anonymous, resource_id=resource_id, access_token=get_request_identity_access_token(request))
        return {"status": "removed", "request_id": request.state.request_id}
    except Exception as error:
        return _map_error(request, error)
