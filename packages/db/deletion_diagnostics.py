from __future__ import annotations

from collections.abc import Mapping
from typing import Any


def response_shape(response: Any) -> str:
    data = getattr(response, "data", None)
    if data is None and isinstance(response, Mapping):
        data = response.get("data")
    if data is None:
        return "empty"
    if isinstance(data, list):
        return "list_empty" if not data else "list"
    if isinstance(data, Mapping):
        return "object"
    return "other"


def status_class(response: Any) -> str:
    status = getattr(response, "status_code", None)
    if not isinstance(status, int):
        return "unknown"
    if 200 <= status < 300:
        return "2xx"
    if 400 <= status < 500:
        return "4xx"
    if 500 <= status < 600:
        return "5xx"
    return "other"


def safe_error_code(error: BaseException) -> str:
    provider_code = getattr(error, "code", None)
    if provider_code == "42501":
        return "permission_denied"
    status = getattr(error, "status_code", None)
    if isinstance(status, int):
        if 400 <= status < 500:
            return "4xx"
        if 500 <= status < 600:
            return "5xx"
    name = type(error).__name__.lower()
    if "timeout" in name:
        return "timeout"
    if "connection" in name:
        return "connection"
    return "provider_failure"


def emit_deletion_diagnostic(
    logger: Any,
    *,
    category: str,
    request_id: str,
    duration_ms: int,
    response: Any = None,
    affected_rows: bool | None = None,
    error: BaseException | None = None,
) -> None:
    logger.info(
        "privacy_delete_diagnostic category=%s request_id=%s duration_ms=%d "
        "http_status_class=%s response_shape=%s affected_rows=%s "
        "provider_error_code=%s exception_type=%s",
        category,
        request_id,
        min(60_000, max(0, duration_ms)),
        status_class(response) if response is not None else "unknown",
        response_shape(response) if response is not None else "unknown",
        "yes" if affected_rows is True else "no" if affected_rows is False else "unknown",
        safe_error_code(error) if error is not None else "none",
        type(error).__name__ if error is not None else "none",
    )
