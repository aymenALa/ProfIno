from __future__ import annotations

from typing import Any

import httpx
from pydantic import SecretStr, ValidationError

from .llm import (
    InvalidLLMRequest,
    LLMCompletionRequest,
    LLMCompletionResponse,
    LLMFinishReason,
    LLMGateway,
    LLMGatewayError,
    LLMProviderAuthenticationError,
    LLMProviderMetadata,
    LLMProviderRateLimited,
    LLMProviderTimeout,
    LLMProviderUnavailable,
    LLMQuotaExceeded,
    LLMQuotaPort,
    LLMUsage,
    MalformedLLMResponse,
    UnsupportedLLMModel,
    _estimate_tokens,
)
from .quota import QuotaError, QuotaPrincipal, QuotaReservation, TokenQuotaExceeded


class LunaLLMGateway:
    """Disabled-by-default-compatible adapter for the verified Luna API shape.

    The adapter speaks the documented OpenAI-compatible chat-completions
    contract. It is server-side only and receives an injectable HTTP client so
    tests can prove normalization without making a provider request.
    """

    MAX_RESPONSE_BYTES = 1_000_000
    MAX_CONTENT_CHARS = 32_000

    def __init__(
        self,
        *,
        api_key: SecretStr,
        model: str,
        base_url: str = "https://api.experientiallabs.ai/v1",
        timeout_seconds: float = 30.0,
        quota_service: LLMQuotaPort | None = None,
        http_client: httpx.Client | None = None,
    ) -> None:
        if not model or model == "not-configured":
            raise UnsupportedLLMModel("A Luna model must be configured.")
        if timeout_seconds <= 0:
            raise InvalidLLMRequest("The Luna request timeout must be positive.")
        parsed = httpx.URL(base_url)
        if (
            parsed.scheme != "https"
            or parsed.host != "api.experientiallabs.ai"
            or parsed.username
            or parsed.password
        ):
            raise InvalidLLMRequest("The Luna endpoint must be HTTPS without credentials.")
        self._api_key = api_key
        self._model = model
        self._base_url = str(parsed).rstrip("/")
        self._timeout = httpx.Timeout(
            timeout_seconds,
            connect=timeout_seconds,
            read=timeout_seconds,
            write=timeout_seconds,
            pool=timeout_seconds,
        )
        self._quota_service = quota_service
        self._http_client = http_client or httpx.Client(timeout=self._timeout)

    def complete(
        self,
        request: LLMCompletionRequest,
        *,
        quota_principal: QuotaPrincipal | None = None,
        request_id: str | None = None,
    ) -> LLMCompletionResponse:
        self._validate_model(request)
        estimated = _estimate_tokens(request.messages) + request.parameters.max_output_tokens
        if _estimate_tokens(request.messages) > request.max_input_tokens:
            raise InvalidLLMRequest("The request exceeds the maximum input token budget.")

        reservation: QuotaReservation | None = None
        if self._quota_service is not None:
            if quota_principal is None:
                raise InvalidLLMRequest("A quota principal is required for quota-backed generation.")
            try:
                reservation = self._quota_service.reserve_tokens(
                    quota_principal, estimated, request_id=request_id
                )
            except TokenQuotaExceeded:
                raise LLMQuotaExceeded("The LLM token quota was exceeded.") from None
            except QuotaError:
                raise LLMQuotaExceeded("The LLM quota could not be reserved.") from None

        try:
            response = self._complete_remote(request, request_id=request_id)
        except LLMGatewayError:
            self._release(quota_principal, reservation, request_id)
            raise
        except Exception:
            self._release(quota_principal, reservation, request_id)
            raise LLMProviderUnavailable("The Luna provider is unavailable.") from None

        if reservation is not None and quota_principal is not None and self._quota_service is not None:
            try:
                self._quota_service.finalize_tokens(
                    quota_principal,
                    reservation.reservation_id,
                    response.usage.total_tokens,
                    request_id=request_id,
                )
            except QuotaError:
                self._release(quota_principal, reservation, request_id)
                raise LLMQuotaExceeded("The LLM quota could not be finalized.") from None
        return response

    def _complete_remote(
        self,
        request: LLMCompletionRequest,
        *,
        request_id: str | None,
    ) -> LLMCompletionResponse:
        payload: dict[str, Any] = {
            "model": request.model.model,
            "messages": [message.model_dump(mode="json") for message in request.messages],
            "temperature": request.parameters.temperature,
            "top_p": request.parameters.top_p,
            "max_tokens": request.parameters.max_output_tokens,
            "gateway": {
                "retry": {
                    "max_attempts_per_route": 1,
                    "max_total_attempts": 1,
                    "backoff": {"type": "none"},
                },
                "routing": {"allow_fallbacks": False},
            },
        }
        if request.parameters.stop:
            payload["stop"] = request.parameters.stop
        headers = {
            "Authorization": f"Bearer {self._api_key.get_secret_value()}",
            "Content-Type": "application/json",
        }
        if request_id:
            headers["Idempotency-Key"] = request_id[:128]
        try:
            response = self._http_client.post(
                f"{self._base_url}/chat/completions",
                json=payload,
                headers=headers,
                timeout=self._timeout,
            )
        except httpx.TimeoutException:
            raise LLMProviderTimeout("The Luna provider timed out.") from None
        except httpx.TransportError:
            raise LLMProviderUnavailable("The Luna provider is unavailable.") from None

        if response.status_code in {401, 403}:
            raise LLMProviderAuthenticationError("The Luna provider rejected authentication.")
        if response.status_code == 400:
            raise InvalidLLMRequest("The Luna provider rejected the request.")
        if response.status_code == 404:
            raise UnsupportedLLMModel("The configured Luna model is not available.")
        if response.status_code == 429:
            raise LLMProviderRateLimited("The Luna provider rate-limited the request.")
        if response.status_code >= 500:
            raise LLMProviderUnavailable("The Luna provider is unavailable.")
        if response.status_code >= 400:
            raise LLMProviderUnavailable("The Luna provider rejected the request.")
        if len(response.content) > self.MAX_RESPONSE_BYTES:
            raise MalformedLLMResponse("The Luna provider response was too large.")

        try:
            body = response.json()
            choice = body["choices"][0]
            message = choice["message"]
            content = message["content"]
            usage_body = body["usage"]
            usage = LLMUsage(
                prompt_tokens=usage_body["prompt_tokens"],
                completion_tokens=usage_body["completion_tokens"],
                total_tokens=usage_body["total_tokens"],
            )
            finish_reason = self._map_finish_reason(choice["finish_reason"])
            if not isinstance(content, str) or not content.strip() or len(content) > self.MAX_CONTENT_CHARS:
                raise ValueError("invalid content")
            response_model = body.get("model") or request.model.model
            provider_request_id = response.headers.get("x-request-id") or request_id
            return LLMCompletionResponse(
                content=content,
                usage=usage,
                finish_reason=finish_reason,
                provider=LLMProviderMetadata(
                    provider="luna",
                    model=response_model,
                    request_id=provider_request_id,
                ),
            )
        except (KeyError, IndexError, TypeError, ValueError, ValidationError):
            raise MalformedLLMResponse("The Luna provider response was malformed.") from None

    @staticmethod
    def _validate_model(request: LLMCompletionRequest) -> None:
        if request.model.provider != "luna":
            raise UnsupportedLLMModel("The Luna gateway supports only the Luna provider.")

    @staticmethod
    def _map_finish_reason(value: object) -> LLMFinishReason:
        if value == "stop":
            return LLMFinishReason.STOP
        if value == "length":
            return LLMFinishReason.LENGTH
        if value in {"tool_calls", "function_call"}:
            return LLMFinishReason.TOOL_CALL
        if value == "content_filter":
            return LLMFinishReason.CONTENT_FILTER
        raise MalformedLLMResponse("The Luna provider returned an invalid finish reason.")

    def _release(
        self,
        principal: QuotaPrincipal | None,
        reservation: QuotaReservation | None,
        request_id: str | None,
    ) -> None:
        if reservation is not None and principal is not None and self._quota_service is not None:
            try:
                self._quota_service.release_tokens(
                    principal, reservation.reservation_id, request_id=request_id
                )
            except QuotaError:
                pass
