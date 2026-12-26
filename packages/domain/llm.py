from __future__ import annotations

import time
from enum import StrEnum
from typing import Protocol
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .quota import (
    QuotaError,
    QuotaPrincipal,
    QuotaReservation,
    QuotaService,
    TokenQuotaExceeded,
)


class LLMMessageRole(StrEnum):
    SYSTEM = "system"
    USER = "user"
    ASSISTANT = "assistant"
    TOOL = "tool"


class LLMFinishReason(StrEnum):
    STOP = "stop"
    LENGTH = "length"
    TOOL_CALL = "tool_call"
    CONTENT_FILTER = "content_filter"


class LLMModelIdentifier(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: str = Field(min_length=1, max_length=64)
    model: str = Field(min_length=1, max_length=128)


class LLMMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: LLMMessageRole
    content: str = Field(min_length=1, max_length=32_000)

    @field_validator("content")
    @classmethod
    def reject_blank_content(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("message content must contain non-whitespace characters")
        return value


class LLMGenerationParameters(BaseModel):
    model_config = ConfigDict(extra="forbid")

    temperature: float = Field(default=0.2, ge=0.0, le=2.0)
    top_p: float = Field(default=1.0, gt=0.0, le=1.0)
    max_output_tokens: int = Field(default=512, gt=0, le=32_000)
    stop: list[str] = Field(default_factory=list, max_length=8)


class LLMCompletionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model: LLMModelIdentifier
    messages: list[LLMMessage] = Field(min_length=1, max_length=128)
    parameters: LLMGenerationParameters = Field(default_factory=LLMGenerationParameters)
    max_input_tokens: int = Field(default=8_000, gt=0, le=128_000)

    @model_validator(mode="after")
    def validate_message_budget(self) -> LLMCompletionRequest:
        if sum(len(message.content) for message in self.messages) > 512_000:
            raise ValueError("combined message content exceeds the request limit")
        return self


class LLMUsage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    prompt_tokens: int = Field(ge=0)
    completion_tokens: int = Field(ge=0)
    total_tokens: int = Field(ge=0)

    @model_validator(mode="after")
    def validate_total(self) -> LLMUsage:
        if self.total_tokens != self.prompt_tokens + self.completion_tokens:
            raise ValueError("total_tokens must equal prompt_tokens plus completion_tokens")
        return self


class LLMProviderMetadata(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: str = Field(min_length=1, max_length=64)
    model: str = Field(min_length=1, max_length=128)
    request_id: str | None = Field(default=None, max_length=128)


class LLMCompletionResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content: str
    usage: LLMUsage
    finish_reason: LLMFinishReason
    provider: LLMProviderMetadata


class LLMGatewayError(Exception):
    """Safe provider-neutral LLM error; raw provider exceptions are never retained."""

    error_code = "LLM_ERROR"
    retryable = False


class ProviderDisabled(LLMGatewayError):
    error_code = "LLM_PROVIDER_DISABLED"


class InvalidLLMRequest(LLMGatewayError):
    error_code = "LLM_INVALID_REQUEST"


class LLMProviderTimeout(LLMGatewayError):
    error_code = "LLM_PROVIDER_TIMEOUT"
    retryable = True


class LLMProviderUnavailable(LLMGatewayError):
    error_code = "LLM_PROVIDER_UNAVAILABLE"
    retryable = True


class LLMProviderAuthenticationError(LLMGatewayError):
    error_code = "LLM_PROVIDER_AUTHENTICATION_FAILED"


class LLMProviderRateLimited(LLMGatewayError):
    error_code = "LLM_PROVIDER_RATE_LIMITED"
    retryable = True


class LLMQuotaExceeded(LLMGatewayError):
    error_code = "LLM_QUOTA_EXCEEDED"
    retryable = True


class UnsupportedLLMModel(LLMGatewayError):
    error_code = "LLM_MODEL_UNSUPPORTED"


class MalformedLLMResponse(LLMGatewayError):
    error_code = "LLM_RESPONSE_MALFORMED"


class LLMQuotaPort(Protocol):
    def reserve_tokens(self, principal: QuotaPrincipal, amount: int, *, request_id: str | None = None) -> QuotaReservation: ...

    def finalize_tokens(self, principal: QuotaPrincipal, reservation_id: UUID, actual: int, *, request_id: str | None = None): ...

    def release_tokens(self, principal: QuotaPrincipal, reservation_id: UUID, *, request_id: str | None = None): ...


class LLMGateway(Protocol):
    def complete(
        self,
        request: LLMCompletionRequest,
        *,
        quota_principal: QuotaPrincipal | None = None,
        request_id: str | None = None,
    ) -> LLMCompletionResponse: ...


class DisabledLLMGateway:
    def complete(
        self,
        request: LLMCompletionRequest,
        *,
        quota_principal: QuotaPrincipal | None = None,
        request_id: str | None = None,
    ) -> LLMCompletionResponse:
        raise ProviderDisabled("The LLM provider is disabled.")


class FakeLLMGateway:
    """Deterministic, no-network gateway for orchestration and quota tests."""

    def __init__(
        self,
        *,
        quota_service: LLMQuotaPort | None = None,
        latency_seconds: float = 0.0,
        timeout_seconds: float = 30.0,
        failure: str | None = None,
    ) -> None:
        if latency_seconds < 0 or timeout_seconds <= 0:
            raise InvalidLLMRequest("Fake gateway timing values are invalid.")
        if failure not in {None, "timeout", "unavailable", "invalid_request", "rate_limited", "malformed_response"}:
            raise InvalidLLMRequest("The fake gateway failure mode is unsupported.")
        self._quota_service = quota_service
        self._latency_seconds = latency_seconds
        self._timeout_seconds = timeout_seconds
        self._failure = failure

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
                    quota_principal,
                    estimated,
                    request_id=request_id,
                )
            except TokenQuotaExceeded:
                raise LLMQuotaExceeded("The LLM token quota was exceeded.") from None
            except QuotaError:
                raise LLMQuotaExceeded("The LLM quota could not be reserved.") from None

        try:
            response = self._generate(request, request_id=request_id)
        except LLMGatewayError:
            self._release(quota_principal, reservation, request_id)
            raise
        except Exception:
            self._release(quota_principal, reservation, request_id)
            raise MalformedLLMResponse("The fake provider returned an invalid response.") from None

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

    def _generate(self, request: LLMCompletionRequest, *, request_id: str | None) -> LLMCompletionResponse:
        if self._latency_seconds > self._timeout_seconds or self._failure == "timeout":
            raise LLMProviderTimeout("The fake provider timed out.")
        if self._latency_seconds:
            time.sleep(self._latency_seconds)
        if self._failure == "unavailable":
            raise LLMProviderUnavailable("The fake provider is unavailable.")
        if self._failure == "invalid_request":
            raise InvalidLLMRequest("The fake provider rejected the request.")
        if self._failure == "rate_limited":
            raise LLMProviderRateLimited("The fake provider rate-limited the request.")
        if self._failure == "malformed_response":
            raise MalformedLLMResponse("The fake provider response was malformed.")

        last_message = request.messages[-1].content
        content = f"Fake response: {last_message[:256]}"
        prompt_tokens = _estimate_tokens(request.messages)
        completion_tokens = min(request.parameters.max_output_tokens, max(1, _estimate_tokens([LLMMessage(role=LLMMessageRole.ASSISTANT, content=content)])))
        return LLMCompletionResponse(
            content=content,
            usage=LLMUsage(
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                total_tokens=prompt_tokens + completion_tokens,
            ),
            finish_reason=LLMFinishReason.STOP,
            provider=LLMProviderMetadata(
                provider=request.model.provider,
                model=request.model.model,
                request_id=request_id,
            ),
        )

    @staticmethod
    def _validate_model(request: LLMCompletionRequest) -> None:
        if request.model.provider != "fake":
            raise UnsupportedLLMModel("The deterministic gateway supports only the fake provider.")

    def _release(
        self,
        principal: QuotaPrincipal | None,
        reservation: QuotaReservation | None,
        request_id: str | None,
    ) -> None:
        if reservation is not None and principal is not None and self._quota_service is not None:
            try:
                self._quota_service.release_tokens(
                    principal,
                    reservation.reservation_id,
                    request_id=request_id,
                )
            except QuotaError:
                # The original provider error remains the safe error exposed to callers.
                pass


def _estimate_tokens(messages: list[LLMMessage]) -> int:
    return max(1, sum(max(1, len(message.content) // 4) for message in messages))


def create_llm_gateway(settings, *, quota_service: QuotaService | None = None) -> LLMGateway:
    if not settings.llm_enabled or settings.llm_provider == "disabled":
        return DisabledLLMGateway()
    if settings.llm_provider == "fake":
        return FakeLLMGateway(
            quota_service=quota_service,
            timeout_seconds=settings.llm_request_timeout_seconds,
        )
    if settings.llm_provider == "groq":
        from .groq import GroqLLMGateway

        if settings.llm_provider_api_key is None:
            raise UnsupportedLLMModel("The Groq provider requires a server-side API key.")
        return GroqLLMGateway(
            api_key=settings.llm_provider_api_key,
            model=settings.llm_model,
            base_url=settings.llm_provider_base_url,
            timeout_seconds=settings.llm_request_timeout_seconds,
            quota_service=quota_service,
        )
    if settings.llm_provider == "luna":
        from .luna import LunaLLMGateway

        if settings.luna_api_key is None:
            raise UnsupportedLLMModel("The Luna provider requires a server-side API key.")
        return LunaLLMGateway(
            api_key=settings.luna_api_key,
            model=settings.llm_model,
            base_url=settings.luna_endpoint,
            timeout_seconds=settings.llm_request_timeout_seconds,
            quota_service=quota_service,
        )
    raise UnsupportedLLMModel("No adapter is registered for the configured LLM provider.")
