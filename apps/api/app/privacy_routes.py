from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, ValidationError

from packages.domain.privacy import PrivacyAnonymousForbidden, PrivacyDataService
from .contracts import ErrorResponse, FieldError
from .request_identity import RequestIdentityContext, get_request_identity, get_request_identity_access_token

router = APIRouter(prefix="/api/v1/privacy", tags=["privacy"])


class DeletePrivacyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirmation: str


def _service(request: Request) -> PrivacyDataService:
    return request.app.state.privacy_service


def _error(request: Request, status: int, code: str, message: str, retryable: bool = False, fields: list[FieldError] | None = None):
    return JSONResponse(status_code=status, content=ErrorResponse(error_code=code, message=message, request_id=request.state.request_id, retryable=retryable, field_errors=fields or []).model_dump(mode="json"))


def _map(request: Request, error: Exception):
    if isinstance(error, PrivacyAnonymousForbidden):
        return _error(request, 403, "PRIVACY_ANONYMOUS_FORBIDDEN", "Privacy controls require an authenticated learner.")
    return _error(request, 503, "PRIVACY_PROVIDER_UNAVAILABLE", "Privacy data is temporarily unavailable.", True)


@router.get("/summary")
def summary(request: Request, identity: RequestIdentityContext = Depends(get_request_identity), service: PrivacyDataService = Depends(_service)):
    try:
        return {
            **service.summary(
                owner_id=identity.user_id or identity.principal_id,
                identity=identity,
                access_token=get_request_identity_access_token(request),
                request_id=request.state.request_id,
            ).model_dump(mode="json"),
            "request_id": request.state.request_id,
        }
    except Exception as error:
        return _map(request, error)


@router.get("/export")
def export_data(request: Request, identity: RequestIdentityContext = Depends(get_request_identity), service: PrivacyDataService = Depends(_service)):
    try:
        data = service.collect(owner_id=identity.user_id or identity.principal_id, identity=identity, access_token=get_request_identity_access_token(request))
        return {"data": data, "request_id": request.state.request_id}
    except Exception as error:
        return _map(request, error)


@router.delete("/{category}")
async def delete_category(category: str, request: Request, identity: RequestIdentityContext = Depends(get_request_identity), service: PrivacyDataService = Depends(_service)):
    try:
        payload = DeletePrivacyRequest.model_validate(await request.json())
    except (ValidationError, Exception):
        return _error(request, 422, "PRIVACY_CONFIRMATION_REQUIRED", "Explicit confirmation is required to delete personal data.")
    if payload.confirmation != "DELETE":
        return _error(request, 422, "PRIVACY_CONFIRMATION_REQUIRED", "Explicit confirmation is required to delete personal data.")
    if category not in {"communication_preferences", "roadmap_progress", "saved_resources"}:
        return _error(request, 404, "PRIVACY_CATEGORY_NOT_SUPPORTED", "This personal data category is not supported for deletion.")
    try:
        service.delete_category(owner_id=identity.user_id or identity.principal_id, identity=identity, category=category, access_token=get_request_identity_access_token(request))
        return {"status": "deleted", "category": category, "request_id": request.state.request_id}
    except Exception as error:
        return _map(request, error)


@router.post("/delete-all")
async def delete_all(request: Request, identity: RequestIdentityContext = Depends(get_request_identity), service: PrivacyDataService = Depends(_service)):
    try:
        payload = DeletePrivacyRequest.model_validate(await request.json())
    except Exception:
        return _error(request, 422, "PRIVACY_CONFIRMATION_REQUIRED", "Explicit confirmation is required to delete personal data.")
    if payload.confirmation != "DELETE ALL":
        return _error(request, 422, "PRIVACY_CONFIRMATION_REQUIRED", "Explicit confirmation is required to delete all supported personal data.")
    try:
        result = service.delete_all_complete(owner_id=identity.user_id or identity.principal_id, identity=identity, access_token=get_request_identity_access_token(request), request_id=request.state.request_id)
        failed = result.failed
        not_verified = result.not_verified
        return {"status": "deleted" if not failed and not not_verified else "partial", "completed_categories": result.completed, "failed_categories": failed, "not_verified_categories": not_verified, "category_statuses": [item.model_dump(mode="json") for item in result.statuses], "request_id": request.state.request_id}
    except Exception as error:
        return _map(request, error)
