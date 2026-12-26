from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict
from starlette.responses import Response

from packages.auth.gateway import AuthGateway, AuthGatewayError
from packages.domain.privacy import PrivacyDataService

from .contracts import ErrorResponse
from .request_identity import RequestIdentityContext, get_request_identity, get_request_identity_access_token


router = APIRouter(prefix="/api/v1/account", tags=["account"])


class DeleteAccountDataRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirmation: str


def _error(request: Request, status: int, code: str, message: str, *, retryable: bool = False):
    return JSONResponse(
        status_code=status,
        content=ErrorResponse(
            error_code=code,
            message=message,
            request_id=request.state.request_id,
            retryable=retryable,
            field_errors=[],
        ).model_dump(mode="json"),
    )


def _clear_supabase_cookies(response: Response, request: Request) -> None:
    settings = request.app.state.settings
    options = {
        "httponly": True,
        "samesite": settings.session_cookie_same_site,
        "secure": settings.session_cookie_secure,
        "path": "/",
    }
    response.delete_cookie(key=settings.supabase_access_cookie_name, **options)
    response.delete_cookie(key=settings.supabase_refresh_cookie_name, **options)


def _service(request: Request) -> PrivacyDataService:
    return request.app.state.privacy_service


@router.post("/delete-personal-data")
async def delete_personal_data_for_manual_auth_removal(
    request: Request,
    identity: RequestIdentityContext = Depends(get_request_identity),
    service: PrivacyDataService = Depends(_service),
):
    try:
        payload = DeleteAccountDataRequest.model_validate(await request.json())
    except Exception:
        return _error(request, 422, "ACCOUNT_DELETION_CONFIRMATION_REQUIRED", "Explicit confirmation is required.")

    if payload.confirmation != "DELETE ACCOUNT DATA":
        return _error(request, 422, "ACCOUNT_DELETION_CONFIRMATION_REQUIRED", "Explicit confirmation is required.")
    if identity.is_anonymous:
        return _error(request, 403, "ACCOUNT_DELETION_ANONYMOUS_FORBIDDEN", "Permanent account data deletion requires an authenticated learner.")
    if identity.auth_backend != "supabase":
        return _error(request, 503, "ACCOUNT_LIFECYCLE_UNAVAILABLE", "Permanent account lifecycle is unavailable.", retryable=True)

    owner_id = identity.user_id or identity.principal_id
    access_token = get_request_identity_access_token(request)
    if not access_token:
        return _error(request, 401, "ACCOUNT_DELETION_AUTH_REQUIRED", "Authentication credentials are required.")

    try:
        result = service.delete_all_complete(
            owner_id=owner_id,
            identity=identity,
            access_token=access_token,
            request_id=request.state.request_id,
        )
    except Exception:
        return _error(
            request,
            503,
            "ACCOUNT_DATA_DELETION_UNAVAILABLE",
            "Personal data could not be deleted.",
            retryable=True,
        )
    if result.failed or result.not_verified:
        return JSONResponse(
            status_code=200,
            content={
                "status": "partial",
                "completed_categories": result.completed,
                "failed_categories": result.failed,
                "not_verified_categories": result.not_verified,
                "category_statuses": [item.model_dump(mode="json") for item in result.statuses],
                "auth_account_deletion": "manual_dashboard_required",
                "request_id": request.state.request_id,
            },
        )

    session_status = "signed_out"
    try:
        gateway: AuthGateway = request.app.state.auth_gateway
        gateway.sign_out(access_token)
    except AuthGatewayError:
        session_status = "sign_out_pending"

    response = JSONResponse(
        status_code=200,
        content={
            "status": "application_data_deleted_auth_manual",
            "completed_categories": result.completed,
            "failed_categories": [],
            "not_verified_categories": [],
            "category_statuses": [item.model_dump(mode="json") for item in result.statuses],
            "auth_account_deletion": "manual_dashboard_required",
            "session_status": session_status,
            "request_id": request.state.request_id,
        },
    )
    _clear_supabase_cookies(response, request)
    return response
