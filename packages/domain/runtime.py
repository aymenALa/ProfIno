from __future__ import annotations

import json
import unicodedata
from collections.abc import Callable
from urllib.parse import urlsplit
from typing import Literal, Protocol

import httpx
from pydantic import BaseModel, ConfigDict, Field
from pydantic import SecretStr

from .llm import (
    LLMCompletionRequest,
    LLMCompletionResponse,
    LLMFinishReason,
    LLMGenerationParameters,
    LLMGateway,
    LLMGatewayError,
    LLMMessage,
    LLMModelIdentifier,
    LLMProviderMetadata,
    LLMUsage,
)
from .quota import QuotaPrincipal
from .tools import (
    ProfInoToolOrchestrator,
    ToolCallRequest,
    ToolInvocationContext,
    ToolLoopResult,
)


RuntimeCapabilityReason = Literal[
    "not_configured",
    "incomplete_configuration",
    "invalid_configuration",
    "not_implemented",
]


def _anythingllm_configuration_status(settings) -> tuple[bool, RuntimeCapabilityReason | None]:
    required = (
        settings.anythingllm_endpoint,
        settings.anythingllm_workspace_slug,
        settings.anythingllm_api_key,
    )
    if all(value is None or value == "" for value in required):
        return False, "not_configured"
    if any(value is None or value == "" for value in required):
        return False, "incomplete_configuration"
    try:
        AnythingLLMRuntime._validate_endpoint(settings.anythingllm_endpoint)
        AnythingLLMRuntime._validate_workspace_slug(settings.anythingllm_workspace_slug)
    except (TypeError, ValueError):
        return False, "invalid_configuration"
    return True, None


def runtime_configuration_status(settings) -> tuple[bool, RuntimeCapabilityReason | None]:
    if settings.runtime_provider == "native":
        return True, None
    if settings.runtime_provider == "anythingllm":
        return _anythingllm_configuration_status(settings)
    return False, "invalid_configuration"


def runtime_capability_snapshot(settings) -> list[dict[str, object]]:
    configured, reason = _anythingllm_configuration_status(settings)
    selected = settings.runtime_provider
    educational_configured = bool(settings.educational_tree_enabled)
    educational_reason = None if educational_configured else "not_configured"
    native_default = settings.rag_mode == "native"
    return [
        {
            "name": "native",
            "display_label": "ProfIno Native",
            "configured": True,
            "enabled": selected == "native" and settings.rag_mode == "native",
            "available": True,
            "default": native_default,
            "reason": None,
        },
        {
            "name": "anythingllm",
            "display_label": "AnythingLLM",
            "configured": configured,
            "enabled": selected == "anythingllm",
            "available": configured,
            "default": False,
            "reason": reason,
        },
        {
            "name": "hybrid",
            "display_label": "Hybrid",
            "configured": False,
            "enabled": False,
            "available": False,
            "default": False,
            "reason": "not_implemented",
        },
        {
            "name": "educational_tree",
            "display_label": "Educational Professor",
            "configured": educational_configured,
            "enabled": settings.rag_mode == "educational_tree",
            "available": educational_configured,
            "default": settings.rag_mode == "educational_tree" and educational_configured,
            "reason": educational_reason,
        },
    ]


class RuntimeCitationInput(BaseModel):
    """Safe citation metadata supplied to a runtime; internal IDs are excluded."""

    model_config = ConfigDict(extra="forbid")

    ordinal: int = Field(ge=0)
    page_number: int | None = Field(default=None, ge=1)
    section: str | None = Field(default=None, max_length=512)
    source_format: str = Field(min_length=1, max_length=32)
    document_filename: str | None = Field(default=None, max_length=255)
    final_score: float = Field(ge=0.0, le=1.0)


class RuntimeGraphFocusHint(BaseModel):
    """Internal hint only; the ProfIno graph boundary remains authoritative."""

    model_config = ConfigDict(extra="forbid")

    citation_ordinal: int = Field(ge=0)
    reason: Literal["native", "anythingllm", "hybrid"]


class RuntimeToolCall(BaseModel):
    """Bounded tool request proposed by a runtime; server policy remains authoritative."""

    model_config = ConfigDict(extra="forbid")

    tool_name: str = Field(min_length=1, max_length=64)
    arguments: dict[str, object] = Field(default_factory=dict, max_length=32)


class RuntimeCompletionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=1, max_length=4_000)
    model: LLMModelIdentifier
    parameters: LLMGenerationParameters = Field(default_factory=LLMGenerationParameters)
    max_input_tokens: int = Field(default=8_000, gt=0, le=128_000)
    grounded_context: str = Field(default="", max_length=600_000)
    citations: list[RuntimeCitationInput] = Field(default_factory=list, max_length=20)
    conversation_context: list[LLMMessage] = Field(default_factory=list, max_length=32)
    messages: list[LLMMessage] = Field(min_length=1, max_length=4)


class RuntimeCompletionResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content: str = Field(min_length=1, max_length=32_000)
    usage: LLMUsage
    finish_reason: LLMFinishReason
    provider: LLMProviderMetadata
    citations: list[RuntimeCitationInput] = Field(default_factory=list, max_length=20)
    graph_focus_hint: RuntimeGraphFocusHint | None = None
    tool_calls: list[RuntimeToolCall] = Field(default_factory=list, max_length=4)


class RuntimeProviderUnavailable(LLMGatewayError):
    error_code = "RUNTIME_PROVIDER_UNAVAILABLE"
    retryable = True


class RuntimeProviderTimeout(LLMGatewayError):
    error_code = "RUNTIME_PROVIDER_TIMEOUT"
    retryable = True


class RuntimeProviderAuthentication(LLMGatewayError):
    error_code = "RUNTIME_PROVIDER_AUTHENTICATION_FAILED"


class RuntimeProviderRateLimited(LLMGatewayError):
    error_code = "RUNTIME_PROVIDER_RATE_LIMITED"
    retryable = True


class RuntimeProviderInvalidRequest(LLMGatewayError):
    error_code = "RUNTIME_INVALID_REQUEST"


class RuntimeProviderServerError(LLMGatewayError):
    error_code = "RUNTIME_PROVIDER_SERVER_ERROR"
    retryable = True


class RuntimeMalformedResponse(LLMGatewayError):
    error_code = "RUNTIME_RESPONSE_MALFORMED"


class RuntimeMissingAnswer(LLMGatewayError):
    error_code = "RUNTIME_ANSWER_MISSING"


class RuntimeToolExecutionError(LLMGatewayError):
    """Safe runtime-to-tool failure; arguments and intermediate results are discarded."""

    error_code = "RUNTIME_TOOL_EXECUTION_FAILED"

    def __init__(self, category: str) -> None:
        self.category = category
        super().__init__()


class RAGRuntime(Protocol):
    def complete(
        self,
        request: RuntimeCompletionRequest,
        *,
        quota_principal: QuotaPrincipal | None = None,
        request_id: str | None = None,
    ) -> RuntimeCompletionResponse: ...


class NativeRAGRuntime:
    """Adapter preserving the existing provider-neutral LLM gateway behavior."""

    def __init__(self, gateway: LLMGateway) -> None:
        self._gateway = gateway

    def complete(
        self,
        request: RuntimeCompletionRequest,
        *,
        quota_principal: QuotaPrincipal | None = None,
        request_id: str | None = None,
    ) -> RuntimeCompletionResponse:
        generated: LLMCompletionResponse = self._gateway.complete(
            LLMCompletionRequest(
                model=request.model,
                messages=request.messages,
                parameters=request.parameters,
                max_input_tokens=request.max_input_tokens,
            ),
            quota_principal=quota_principal,
            request_id=request_id,
        )
        return RuntimeCompletionResponse(
            content=generated.content,
            usage=generated.usage,
            finish_reason=generated.finish_reason,
            provider=generated.provider,
            citations=request.citations,
            graph_focus_hint=None,
        )


class AnythingLLMRuntime:
    """Server-side AnythingLLM adapter with an injectable, bounded HTTP client."""

    MAX_RESPONSE_BYTES = 1_000_000

    def __init__(
        self,
        *,
        endpoint: str,
        workspace_slug: str,
        api_key: SecretStr,
        timeout_seconds: float = 30.0,
        http_client: httpx.Client | None = None,
    ) -> None:
        self._endpoint = self._validate_endpoint(endpoint)
        self._workspace_slug = self._validate_workspace_slug(workspace_slug)
        self._api_key = api_key
        self._timeout = httpx.Timeout(timeout_seconds)
        self._http_client = http_client or httpx.Client(timeout=self._timeout)

    @staticmethod
    def _validate_endpoint(endpoint: str) -> str:
        if len(endpoint) > 2_048:
            raise ValueError("AnythingLLM endpoint is too long")
        parsed = urlsplit(endpoint)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc or parsed.username or parsed.password:
            raise ValueError("AnythingLLM endpoint must be an HTTP(S) URL without credentials")
        if parsed.query or parsed.fragment:
            raise ValueError("AnythingLLM endpoint must not contain query or fragment data")
        return endpoint.rstrip("/")

    @staticmethod
    def _validate_workspace_slug(workspace_slug: str) -> str:
        if not workspace_slug or len(workspace_slug) > 128 or any(char not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_" for char in workspace_slug):
            raise ValueError("AnythingLLM workspace slug is invalid")
        return workspace_slug

    @staticmethod
    def _normalized(value: str | None) -> str:
        return " ".join(
            unicodedata.normalize("NFKC", value or "")
            .lower()
            .replace("_", " ")
            .replace("-", " ")
            .split()
        )

    def _verified_citations(self, value, allowed: list[RuntimeCitationInput]) -> list[RuntimeCitationInput]:
        if not isinstance(value, list):
            return []
        verified: list[RuntimeCitationInput] = []
        for raw in value[:20]:
            if not isinstance(raw, dict):
                continue
            filename = raw.get("document_filename") or raw.get("filename") or raw.get("title")
            page = raw.get("page_number") or raw.get("page")
            match = next(
                (
                    citation
                    for citation in allowed
                    if filename
                    and self._normalized(str(filename)) == self._normalized(citation.document_filename)
                    and (page is None or page == citation.page_number)
                ),
                None,
            )
            if match is None:
                continue
            # Return only the already-controlled ProfIno projection. Provider
            # section/format/ID fields are hints and are never trusted.
            verified.append(match)
        deduplicated: dict[tuple[int, str], RuntimeCitationInput] = {}
        for citation in verified:
            deduplicated[(citation.ordinal, citation.document_filename or "")] = citation
        return list(deduplicated.values())

    def complete(
        self,
        request: RuntimeCompletionRequest,
        *,
        quota_principal: QuotaPrincipal | None = None,
        request_id: str | None = None,
    ) -> RuntimeCompletionResponse:
        request_url = f"{self._endpoint}/api/v1/workspace/{self._workspace_slug}/chat"
        payload = {
            "message": request.messages[-1].content,
            "mode": "query",
            "sessionId": request_id or "profino-runtime",
        }
        try:
            response = self._http_client.post(
                request_url,
                json=payload,
                headers={"Authorization": f"Bearer {self._api_key.get_secret_value()}"},
                timeout=self._timeout,
            )
        except httpx.TimeoutException:
            raise RuntimeProviderTimeout() from None
        except httpx.TransportError:
            raise RuntimeProviderUnavailable() from None

        if response.status_code in {401, 403}:
            raise RuntimeProviderAuthentication() from None
        if response.status_code == 429:
            raise RuntimeProviderRateLimited() from None
        if 400 <= response.status_code < 500:
            raise RuntimeProviderInvalidRequest() from None
        if response.status_code >= 500:
            raise RuntimeProviderServerError() from None
        if len(response.content) > self.MAX_RESPONSE_BYTES:
            raise RuntimeMalformedResponse() from None
        try:
            data = response.json()
        except (ValueError, json.JSONDecodeError):
            raise RuntimeMalformedResponse() from None
        if not isinstance(data, dict):
            raise RuntimeMalformedResponse() from None
        if data.get("version") not in {None, "1"}:
            raise RuntimeMalformedResponse() from None
        if data.get("type") not in {None, "textResponse"}:
            raise RuntimeMalformedResponse() from None
        answer = data.get("textResponse") or data.get("answer") or data.get("response")
        if not isinstance(answer, str) or not answer.strip():
            raise RuntimeMissingAnswer() from None
        if len(answer) > 32_000:
            raise RuntimeMalformedResponse() from None
        raw_citations = data.get("sources") or data.get("citations")
        if isinstance(raw_citations, list) and len(raw_citations) > 20:
            raise RuntimeMalformedResponse() from None
        citations = self._verified_citations(raw_citations, request.citations)
        return RuntimeCompletionResponse(
            content=answer,
            usage=LLMUsage(prompt_tokens=0, completion_tokens=0, total_tokens=0),
            finish_reason=LLMFinishReason.STOP,
            provider=LLMProviderMetadata(provider="anythingllm", model=request.model.model, request_id=request_id),
            citations=citations,
            graph_focus_hint=None,
        )


class UnconfiguredAnythingLLMRuntime:
    """Explicit AnythingLLM selection fails safely without constructing a client."""

    def __init__(self, reason: RuntimeCapabilityReason) -> None:
        self._reason = reason

    def complete(
        self,
        request: RuntimeCompletionRequest,
        *,
        quota_principal: QuotaPrincipal | None = None,
        request_id: str | None = None,
    ) -> RuntimeCompletionResponse:
        raise RuntimeProviderUnavailable()


class RuntimeToolCoordinator:
    """Connects runtime-proposed calls to the internal bounded orchestrator only."""

    def __init__(self, orchestrator: ProfInoToolOrchestrator) -> None:
        self._orchestrator = orchestrator

    def continue_response(
        self,
        initial: RuntimeCompletionResponse,
        *,
        context: ToolInvocationContext,
        request_id: str,
        continuation: Callable[[RuntimeCompletionResponse, ToolLoopResult], RuntimeCompletionResponse],
    ) -> RuntimeCompletionResponse:
        if not initial.tool_calls:
            return initial
        calls = tuple(
            ToolCallRequest(
                tool_name=call.tool_name,
                arguments=call.arguments,
                request_id=f"{request_id}:tool:{index + 1}",
                conversation_id=context.conversation_id,
            )
            for index, call in enumerate(initial.tool_calls)
        )
        tool_result = self._orchestrator.execute(calls, context, request_id=request_id)
        if not tool_result.success:
            raise RuntimeToolExecutionError(tool_result.category) from None
        final = continuation(initial, tool_result)
        if final.tool_calls:
            raise RuntimeToolExecutionError("nested_runtime_tool_calls") from None
        return final


class FakeToolRuntime:
    """Deterministic no-network runtime used to verify the continuation contract."""

    def __init__(
        self,
        *,
        tool_calls: tuple[RuntimeToolCall, ...] = (),
        final_answer: str = "The bounded internal lookup completed.",
    ) -> None:
        self._tool_calls = tool_calls
        self._final_answer = final_answer

    def complete(
        self,
        request: RuntimeCompletionRequest,
        *,
        quota_principal: QuotaPrincipal | None = None,
        request_id: str | None = None,
    ) -> RuntimeCompletionResponse:
        return RuntimeCompletionResponse(
            content="A bounded internal lookup was requested." if self._tool_calls else self._final_answer,
            usage=LLMUsage(prompt_tokens=0, completion_tokens=0, total_tokens=0),
            finish_reason=LLMFinishReason.TOOL_CALL if self._tool_calls else LLMFinishReason.STOP,
            provider=LLMProviderMetadata(provider="fake-runtime", model=request.model.model, request_id=request_id),
            citations=request.citations,
            tool_calls=list(self._tool_calls),
        )

    def complete_with_tools(
        self,
        request: RuntimeCompletionRequest,
        *,
        coordinator: RuntimeToolCoordinator,
        context: ToolInvocationContext,
        request_id: str,
    ) -> RuntimeCompletionResponse:
        initial = self.complete(request, request_id=request_id)

        def finish(response: RuntimeCompletionResponse, tool_result: ToolLoopResult) -> RuntimeCompletionResponse:
            del response
            return RuntimeCompletionResponse(
                content=self._final_answer,
                usage=LLMUsage(prompt_tokens=0, completion_tokens=0, total_tokens=0),
                finish_reason=LLMFinishReason.STOP,
                provider=LLMProviderMetadata(provider="fake-runtime", model=request.model.model, request_id=request_id),
                citations=request.citations,
                graph_focus_hint=initial.graph_focus_hint,
                tool_calls=[],
            )

        return coordinator.continue_response(
            initial,
            context=context,
            request_id=request_id,
            continuation=finish,
        )


def create_rag_runtime(settings, gateway: LLMGateway) -> RAGRuntime:
    if settings.runtime_provider == "native":
        return NativeRAGRuntime(gateway)
    if settings.runtime_provider == "anythingllm":
        configured, reason = runtime_configuration_status(settings)
        if not configured:
            return UnconfiguredAnythingLLMRuntime(reason or "invalid_configuration")
        return AnythingLLMRuntime(
            endpoint=settings.anythingllm_endpoint,
            workspace_slug=settings.anythingllm_workspace_slug,
            api_key=settings.anythingllm_api_key,
            timeout_seconds=settings.anythingllm_timeout_seconds,
        )
    raise ValueError("Unsupported runtime provider")


def create_rag_runtimes(settings, gateway: LLMGateway) -> dict[str, RAGRuntime]:
    """Build the server-side runtime registry without contacting providers."""
    native = NativeRAGRuntime(gateway)
    configured, reason = _anythingllm_configuration_status(settings)
    anythingllm: RAGRuntime
    if configured:
        anythingllm = AnythingLLMRuntime(
            endpoint=settings.anythingllm_endpoint,
            workspace_slug=settings.anythingllm_workspace_slug,
            api_key=settings.anythingllm_api_key,
            timeout_seconds=settings.anythingllm_timeout_seconds,
        )
    else:
        anythingllm = UnconfiguredAnythingLLMRuntime(reason or "invalid_configuration")
    return {"native": native, "anythingllm": anythingllm}


def available_rag_runtime_names(settings) -> set[str]:
    """Return explicitly usable runtime names from configuration only."""
    names = {"native"}
    configured, _ = _anythingllm_configuration_status(settings)
    if configured:
        names.add("anythingllm")
    return names
