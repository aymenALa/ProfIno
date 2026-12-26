from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from packages.domain.communication_preferences import (
    CommunicationPreferencesAnonymousForbidden,
    CommunicationPreferencesProviderUnavailable,
)
from .contracts import CommunicationPreferencesResponse, CommunicationPreferencesUpdateRequest, ErrorResponse, FieldError
from .request_identity import RequestIdentityContext, get_request_identity, get_request_identity_access_token

router = APIRouter(prefix="/api/v1/communication-preferences", tags=["communication-preferences"])


def _service(request: Request):
    return request.app.state.communication_preferences_service


def _error(request: Request, status: int, code: str, message: str, retryable: bool = False, fields: list[FieldError] | None = None):
    payload = ErrorResponse(error_code=code, message=message, request_id=request.state.request_id, retryable=retryable, field_errors=fields or [])
    return JSONResponse(status_code=status, content=payload.model_dump(mode="json"))


def _map_error(request: Request, error: Exception):
    if isinstance(error, CommunicationPreferencesAnonymousForbidden):
        return _error(request, 403, "COMMUNICATION_PREFERENCES_ANONYMOUS_FORBIDDEN", "Communication preferences require an authenticated learner.")
    if isinstance(error, CommunicationPreferencesProviderUnavailable):
        return _error(request, 503, "COMMUNICATION_PREFERENCES_PROVIDER_UNAVAILABLE", "Communication preferences are temporarily unavailable.", True)
    return _error(request, 500, "COMMUNICATION_PREFERENCES_INTERNAL_ERROR", "Communication preferences could not be processed.", True)


def _response(record) -> CommunicationPreferencesResponse:
    data = record.model_dump(mode="json")
    data.pop("owner_id", None)
    return CommunicationPreferencesResponse.model_validate(data)


@router.get("", response_model=CommunicationPreferencesResponse)
def get_preferences(request: Request, identity: RequestIdentityContext = Depends(get_request_identity), service=Depends(_service)):
    try:
        return _response(service.get(owner_id=identity.user_id or identity.principal_id, is_anonymous=identity.is_anonymous, access_token=get_request_identity_access_token(request)))
    except Exception as error:
        return _map_error(request, error)


@router.put("", response_model=CommunicationPreferencesResponse)
async def update_preferences(request: Request, identity: RequestIdentityContext = Depends(get_request_identity), service=Depends(_service)):
    try:
        payload = CommunicationPreferencesUpdateRequest.model_validate(await request.json())
    except ValidationError as error:
        fields = [FieldError(field=".".join(str(part) for part in item["loc"]), message="This preference field is invalid.") for item in error.errors()]
        return _error(request, 422, "COMMUNICATION_PREFERENCES_INVALID_UPDATE", "The communication preferences are invalid.", fields=fields)
    except Exception:
        return _error(request, 422, "COMMUNICATION_PREFERENCES_INVALID_UPDATE", "The communication preferences must be a JSON object.")
    try:
        return _response(service.update(owner_id=identity.user_id or identity.principal_id, is_anonymous=identity.is_anonymous, changes=payload.model_dump(exclude_unset=True), access_token=get_request_identity_access_token(request)))
    except Exception as error:
        return _map_error(request, error)


@router.post("/opt-out", response_model=CommunicationPreferencesResponse)
def opt_out(request: Request, identity: RequestIdentityContext = Depends(get_request_identity), service=Depends(_service)):
    try:
        return _response(service.update(owner_id=identity.user_id or identity.principal_id, is_anonymous=identity.is_anonymous, changes={"newsletter_opt_in": False, "learning_updates_opt_in": False, "product_updates_opt_in": False}, access_token=get_request_identity_access_token(request)))
    except Exception as error:
        return _map_error(request, error)


@router.delete("", status_code=204)
def delete_preferences(request: Request, identity: RequestIdentityContext = Depends(get_request_identity), service=Depends(_service)):
    try:
        service.delete(owner_id=identity.user_id or identity.principal_id, is_anonymous=identity.is_anonymous, access_token=get_request_identity_access_token(request))
        return None
    except Exception as error:
        return _map_error(request, error)
