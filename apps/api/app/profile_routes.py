from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from packages.domain.profile import (
    ProfileAnonymousForbidden,
    ProfileNotFound,
    ProfileProviderTimeout,
    ProfileProviderUnavailable,
    ProfileService,
)

from .contracts import ErrorResponse, FieldError, ProfileResponse, ProfileUpdateRequest
from .request_identity import RequestIdentityContext, get_request_identity, get_request_identity_access_token


router = APIRouter(prefix="/api/v1/profile", tags=["profile"])


def _error(
    request: Request,
    *,
    status_code: int,
    error_code: str,
    message: str,
    retryable: bool = False,
    field_errors: list[FieldError] | None = None,
) -> JSONResponse:
    payload = ErrorResponse(
        error_code=error_code,
        message=message,
        request_id=request.state.request_id,
        retryable=retryable,
        field_errors=field_errors or [],
    )
    return JSONResponse(status_code=status_code, content=payload.model_dump(mode="json"))


def _service(request: Request) -> ProfileService:
    return request.app.state.profile_service


def _profile_error(request: Request, error: Exception) -> JSONResponse:
    if isinstance(error, ProfileAnonymousForbidden):
        return _error(
            request,
            status_code=403,
            error_code="PROFILE_ANONYMOUS_FORBIDDEN",
            message="Anonymous users cannot access profiles.",
        )
    if isinstance(error, ProfileNotFound):
        return _error(
            request,
            status_code=404,
            error_code="PROFILE_NOT_FOUND",
            message="The caller profile was not found.",
        )
    if isinstance(error, ProfileProviderTimeout):
        return _error(
            request,
            status_code=504,
            error_code="PROFILE_PROVIDER_TIMEOUT",
            message="The profile provider timed out.",
            retryable=True,
        )
    if isinstance(error, ProfileProviderUnavailable):
        return _error(
            request,
            status_code=503,
            error_code="PROFILE_PROVIDER_UNAVAILABLE",
            message="The profile provider is unavailable.",
            retryable=True,
        )
    return _error(
        request,
        status_code=500,
        error_code="PROFILE_INTERNAL_ERROR",
        message="The profile could not be processed.",
        retryable=True,
    )


def _response(profile, request: Request) -> ProfileResponse:
    data = profile.model_dump(mode="json")
    data.pop("id", None)
    data["field"] = data.pop("study_field", "other")
    return ProfileResponse.model_validate(data)


@router.get("", response_model=ProfileResponse)
def get_profile(
    request: Request,
    identity: RequestIdentityContext = Depends(get_request_identity),
    service: ProfileService = Depends(_service),
):
    try:
        profile = service.get_profile(
            user_id=identity.user_id or identity.principal_id,
            is_anonymous=identity.is_anonymous,
            access_token=get_request_identity_access_token(request),
        )
        return _response(profile, request)
    except Exception as error:
        return _profile_error(request, error)


@router.patch("", response_model=ProfileResponse)
async def update_profile(
    request: Request,
    identity: RequestIdentityContext = Depends(get_request_identity),
    service: ProfileService = Depends(_service),
):
    try:
        payload = await request.json()
        update = ProfileUpdateRequest.model_validate(payload)
    except ValidationError as error:
        field_errors = [
            FieldError(field=".".join(str(part) for part in item["loc"]), message=item["msg"])
            for item in error.errors()
        ]
        return _error(
            request,
            status_code=422,
            error_code="PROFILE_INVALID_UPDATE",
            message="The profile update is invalid.",
            field_errors=field_errors,
        )
    except Exception:
        return _error(
            request,
            status_code=422,
            error_code="PROFILE_INVALID_UPDATE",
            message="The profile update must be a JSON object.",
        )

    if not update.model_fields_set:
        return _error(
            request,
            status_code=422,
            error_code="PROFILE_EMPTY_UPDATE",
            message="At least one editable profile field is required.",
        )
    try:
        changes = {name: getattr(update, name) for name in update.model_fields_set}
        if "field" in changes:
            changes["study_field"] = changes.pop("field")
        profile = service.update_profile(
            user_id=identity.user_id or identity.principal_id,
            is_anonymous=identity.is_anonymous,
            changes=changes,
            access_token=get_request_identity_access_token(request),
        )
        return _response(profile, request)
    except Exception as error:
        return _profile_error(request, error)


@router.post("", response_model=ProfileResponse)
async def create_profile(
    request: Request,
    identity: RequestIdentityContext = Depends(get_request_identity),
    service: ProfileService = Depends(_service),
):
    try:
        payload = await request.json()
        update = ProfileUpdateRequest.model_validate(payload)
    except ValidationError:
        return _error(
            request,
            status_code=422,
            error_code="PROFILE_INVALID_CREATE",
            message="The profile data is invalid.",
        )
    except Exception:
        return _error(
            request,
            status_code=422,
            error_code="PROFILE_INVALID_CREATE",
            message="The profile data must be a JSON object.",
        )
    changes = {name: getattr(update, name) for name in update.model_fields_set}
    if "field" in changes:
        changes["study_field"] = changes.pop("field")
    try:
        profile = service.create_profile(
            user_id=identity.user_id or identity.principal_id,
            is_anonymous=identity.is_anonymous,
            changes=changes,
            access_token=get_request_identity_access_token(request),
        )
        return _response(profile, request)
    except Exception as error:
        return _profile_error(request, error)
