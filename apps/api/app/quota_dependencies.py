from __future__ import annotations

from fastapi import Depends, HTTPException, Request

from packages.domain.quota import (
    InvalidQuotaAmount,
    QuotaBackendUnavailable,
    QuotaDecision,
    QuotaError,
    QuotaPrincipal,
    QuotaService,
    RequestQuotaExceeded,
    TokenQuotaExceeded,
)

from .request_identity import RequestIdentityContext, get_request_identity
from .contracts import ErrorResponse


def get_quota_service(request: Request) -> QuotaService:
    return request.app.state.quota_service


def quota_principal(identity: RequestIdentityContext) -> QuotaPrincipal:
    return QuotaPrincipal(
        principal_type=identity.principal_type,
        principal_id=identity.principal_id,
        session_id=identity.session_id,
    )


def require_request_quota(
    request: Request,
    identity: RequestIdentityContext = Depends(get_request_identity),
    service: QuotaService = Depends(get_quota_service),
) -> QuotaDecision:
    """Opt-in dependency for future routes; existing routes are intentionally unmodified."""

    try:
        return service.admit_request(
            quota_principal(identity),
            request_id=getattr(request.state, "request_id", None),
        )
    except RequestQuotaExceeded as error:
        raise _quota_http_error(request, "REQUEST_QUOTA_EXCEEDED", error.status, 429) from None
    except TokenQuotaExceeded as error:
        raise _quota_http_error(request, "TOKEN_QUOTA_EXCEEDED", error.status, 429) from None
    except InvalidQuotaAmount:
        raise _quota_http_error(request, "QUOTA_INVALID_AMOUNT", None, 400) from None
    except QuotaBackendUnavailable:
        raise _quota_http_error(request, "QUOTA_BACKEND_UNAVAILABLE", None, 503) from None
    except QuotaError:
        raise _quota_http_error(request, "QUOTA_UNAVAILABLE", None, 503) from None


def _quota_http_error(request: Request, code: str, status, status_code: int) -> HTTPException:
    detail = ErrorResponse(
        error_code=code,
        message="The request quota could not be admitted." if status_code == 429 else "The quota service is unavailable.",
        request_id=getattr(request.state, "request_id", "unknown"),
        retryable=status_code in {429, 503},
    ).model_dump(mode="json")
    if status is not None and status.retry is not None:
        detail["retry"] = status.retry.model_dump(mode="json")
    raise HTTPException(status_code=status_code, detail=detail)
