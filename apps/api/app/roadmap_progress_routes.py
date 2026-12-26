from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from packages.domain.roadmap_progress import (
    RoadmapProgressAnonymousForbidden,
    RoadmapProgressError,
    RoadmapProgressNotFound,
    RoadmapProgressProviderUnavailable,
    RoadmapProgressService,
)

from .contracts import (
    ErrorResponse,
    FieldError,
    RoadmapProgressListResponse,
    RoadmapProgressResetResponse,
    RoadmapProgressResponse,
    RoadmapProgressUpdateRequest,
)
from .request_identity import RequestIdentityContext, get_request_identity, get_request_identity_access_token


router = APIRouter(prefix="/api/v1/roadmaps", tags=["roadmap-progress"])


def _service(request: Request) -> RoadmapProgressService:
    return request.app.state.roadmap_progress_service


def _error(request: Request, status_code: int, code: str, message: str, retryable: bool = False) -> JSONResponse:
    payload = ErrorResponse(error_code=code, message=message, request_id=request.state.request_id, retryable=retryable)
    return JSONResponse(status_code=status_code, content=payload.model_dump(mode="json"))


def _map_error(request: Request, error: Exception) -> JSONResponse:
    if isinstance(error, RoadmapProgressAnonymousForbidden):
        return _error(request, 403, "ROADMAP_PROGRESS_ANONYMOUS_FORBIDDEN", "Roadmap progress requires an authenticated learner.")
    if isinstance(error, RoadmapProgressNotFound):
        return _error(request, 404, "ROADMAP_PROGRESS_NOT_FOUND", "Roadmap progress was not found.")
    if isinstance(error, RoadmapProgressError) and error.category in {"roadmap_not_found", "node_not_found"}:
        return _error(request, 404, "ROADMAP_NODE_NOT_FOUND", "The requested curriculum topic was not found.")
    if isinstance(error, RoadmapProgressProviderUnavailable):
        return _error(request, 503, "ROADMAP_PROGRESS_PROVIDER_UNAVAILABLE", "Roadmap progress is temporarily unavailable.", True)
    return _error(request, 500, "ROADMAP_PROGRESS_INTERNAL_ERROR", "Roadmap progress could not be processed.", True)


def _response(record) -> RoadmapProgressResponse:
    data = record.model_dump(mode="json")
    data.pop("owner_id", None)
    return RoadmapProgressResponse.model_validate(data)


@router.get("/{roadmap_id}/progress", response_model=RoadmapProgressListResponse)
def list_progress(
    roadmap_id: str,
    request: Request,
    identity: RequestIdentityContext = Depends(get_request_identity),
    service: RoadmapProgressService = Depends(_service),
):
    try:
        if roadmap_id != service._roadmap.roadmap_id:
            raise RoadmapProgressError("roadmap_not_found")
        records = service.list_progress(owner_id=identity.user_id or identity.principal_id, is_anonymous=identity.is_anonymous, access_token=get_request_identity_access_token(request))
        return RoadmapProgressListResponse(roadmap_id=roadmap_id, progress=[_response(record) for record in records], request_id=request.state.request_id)
    except Exception as error:
        return _map_error(request, error)


@router.get("/{roadmap_id}/progress/{node_id}", response_model=RoadmapProgressResponse)
def get_progress(
    roadmap_id: str,
    node_id: str,
    request: Request,
    identity: RequestIdentityContext = Depends(get_request_identity),
    service: RoadmapProgressService = Depends(_service),
):
    try:
        if roadmap_id != service._roadmap.roadmap_id:
            raise RoadmapProgressError("roadmap_not_found")
        record = service.get_progress(owner_id=identity.user_id or identity.principal_id, is_anonymous=identity.is_anonymous, node_id=node_id, access_token=get_request_identity_access_token(request))
        return _response(record)
    except Exception as error:
        return _map_error(request, error)


@router.patch("/{roadmap_id}/progress/{node_id}", response_model=RoadmapProgressResponse)
async def update_progress(
    roadmap_id: str,
    node_id: str,
    request: Request,
    identity: RequestIdentityContext = Depends(get_request_identity),
    service: RoadmapProgressService = Depends(_service),
):
    try:
        payload = RoadmapProgressUpdateRequest.model_validate(await request.json())
    except ValidationError:
        return _error(request, 422, "ROADMAP_PROGRESS_INVALID_UPDATE", "The progress update is invalid.")
    except Exception:
        return _error(request, 422, "ROADMAP_PROGRESS_INVALID_UPDATE", "The progress update must be a JSON object.")
    try:
        if roadmap_id != service._roadmap.roadmap_id:
            raise RoadmapProgressError("roadmap_not_found")
        record = service.update_progress(owner_id=identity.user_id or identity.principal_id, is_anonymous=identity.is_anonymous, node_id=node_id, changes=payload.model_dump(exclude_unset=True), access_token=get_request_identity_access_token(request))
        return _response(record)
    except Exception as error:
        return _map_error(request, error)


@router.delete("/{roadmap_id}/progress/{node_id}", response_model=RoadmapProgressResetResponse)
def reset_progress(
    roadmap_id: str,
    node_id: str,
    request: Request,
    identity: RequestIdentityContext = Depends(get_request_identity),
    service: RoadmapProgressService = Depends(_service),
):
    try:
        if roadmap_id != service._roadmap.roadmap_id:
            raise RoadmapProgressError("roadmap_not_found")
        service.reset_progress(owner_id=identity.user_id or identity.principal_id, is_anonymous=identity.is_anonymous, node_id=node_id, access_token=get_request_identity_access_token(request))
        return RoadmapProgressResetResponse(status="reset", roadmap_id=roadmap_id, node_id=node_id, request_id=request.state.request_id)
    except Exception as error:
        return _map_error(request, error)
