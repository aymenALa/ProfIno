from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
import json
from time import monotonic
from typing import Literal, TypeVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from .document import DocumentError, DocumentNotFound, DocumentOwner, DocumentRecord, DocumentRepository, DocumentStatus, normalize_document_filename


ToolName = Literal["search_owned_documents", "get_owned_document_metadata", "suggest_graph_focus"]
ToolPermissionState = Literal["disabled", "enabled", "unavailable", "denied"]
ToolErrorCategory = Literal[
    "unknown_tool", "tool_disabled", "invalid_input", "not_found", "provider_unavailable",
    "tool_unavailable", "tool_denied", "timeout", "result_too_large",
]
ToolCallCategory = Literal[
    "success", "unknown_tool", "disabled", "invalid_input", "not_found",
    "provider_unavailable", "unavailable", "denied", "timeout", "result_too_large",
]
ToolLoopCategory = Literal[
    "success", "limit_exhausted", "timeout", "unknown_tool", "disabled",
    "unavailable", "denied", "invalid_input", "not_found", "provider_unavailable",
    "arguments_too_large", "result_too_large", "malformed_result",
]


class ToolBoundaryError(Exception):
    category: ToolErrorCategory = "provider_unavailable"
    message = "The tool request could not be completed."


class UnknownToolError(ToolBoundaryError):
    category = "unknown_tool"
    message = "The requested tool is not available."


class ToolDisabledError(ToolBoundaryError):
    category = "tool_disabled"
    message = "The requested tool is disabled."


class ToolInvalidInputError(ToolBoundaryError):
    category = "invalid_input"
    message = "The tool input is invalid."


class ToolNotFoundError(ToolBoundaryError):
    category = "not_found"
    message = "The requested resource was not found in this caller scope."


class ToolProviderUnavailableError(ToolBoundaryError):
    category = "provider_unavailable"
    message = "The tool provider is unavailable."


class ToolUnavailableError(ToolBoundaryError):
    category = "tool_unavailable"
    message = "The requested tool is temporarily unavailable."


class ToolDeniedError(ToolBoundaryError):
    category = "tool_denied"
    message = "The tool request is not permitted in this caller scope."


class ToolTimeoutError(ToolBoundaryError):
    category = "timeout"
    message = "The tool request timed out."


class ToolResultTooLargeError(ToolBoundaryError):
    category = "result_too_large"
    message = "The tool result exceeded its safe limit."


class ToolInput(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ToolCallRequest(BaseModel):
    """Provider-neutral request accepted only by the internal dispatcher."""

    model_config = ConfigDict(extra="forbid")

    tool_name: str = Field(min_length=1, max_length=64)
    arguments: dict[str, object] = Field(default_factory=dict, max_length=32)
    request_id: str = Field(min_length=1, max_length=128)
    conversation_id: UUID | None = None


class ToolCallResult(BaseModel):
    """Safe dispatcher projection; provider and caller secrets never enter it."""

    model_config = ConfigDict(extra="forbid")

    tool_name: str = Field(min_length=1, max_length=64)
    success: bool
    category: ToolCallCategory
    result: dict[str, object] | None = None
    citation_hints: list[dict[str, object]] = Field(default_factory=list, max_length=20)
    graph_focus_hint: dict[str, object] | None = None
    request_id: str = Field(min_length=1, max_length=128)


class ToolExecutionLimits(BaseModel):
    """Hard limits for one internal turn; values are never client-controlled."""

    model_config = ConfigDict(extra="forbid")

    max_tool_calls: int = Field(default=4, ge=0, le=20)
    max_total_time_ms: int = Field(default=2_000, ge=1, le=10_000)
    max_arguments_chars: int = Field(default=8_000, ge=128, le=32_000)
    max_result_chars: int = Field(default=32_000, ge=1_024, le=64_000)
    max_nested_depth: int = Field(default=1, ge=0, le=5)


class ToolLoopResult(BaseModel):
    """Final orchestration projection; intermediate calls are intentionally omitted."""

    model_config = ConfigDict(extra="forbid")

    success: bool
    category: ToolLoopCategory
    result: dict[str, object] | None = None
    citation_hints: list[dict[str, object]] = Field(default_factory=list, max_length=20)
    graph_focus_hint: dict[str, object] | None = None
    request_id: str = Field(min_length=1, max_length=128)
    tool_count: int = Field(ge=0, le=20)


class SearchOwnedDocumentsInput(ToolInput):
    query: str = Field(default="", max_length=4_000)
    limit: int = Field(default=10, ge=1, le=20)
    ready_only: bool = True


class OwnedDocumentMetadata(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_id: UUID
    original_filename: str = Field(min_length=1, max_length=255)
    content_type: str = Field(min_length=1, max_length=255)
    size_bytes: int = Field(ge=0)
    status: DocumentStatus
    source_type: str = Field(min_length=1, max_length=32)
    page_count: int | None = Field(default=None, ge=1)
    created_at: str
    updated_at: str

    @classmethod
    def from_record(cls, document: DocumentRecord) -> OwnedDocumentMetadata:
        return cls(
            document_id=document.id,
            original_filename=normalize_document_filename(document.original_filename),
            content_type=document.content_type,
            size_bytes=document.size_bytes,
            status=document.status,
            source_type=document.source_type.value,
            page_count=document.page_count,
            created_at=document.created_at.isoformat(),
            updated_at=document.updated_at.isoformat(),
        )


class SearchOwnedDocumentsOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    documents: list[OwnedDocumentMetadata] = Field(max_length=20)


class GetOwnedDocumentMetadataInput(ToolInput):
    document_id: UUID


class GetOwnedDocumentMetadataOutput(OwnedDocumentMetadata):
    pass


class SuggestGraphFocusInput(ToolInput):
    document_id: UUID


class GraphFocusSuggestion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    available: bool
    document_filename: str | None = Field(default=None, max_length=255)
    source_format: str | None = Field(default=None, max_length=32)
    reason: Literal["owned_ready_document", "document_unavailable"]


class SuggestGraphFocusOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    suggestion: GraphFocusSuggestion


@dataclass(frozen=True)
class ToolInvocationContext:
    """Caller scope supplied by the server; it is never accepted as tool input."""

    owner: DocumentOwner
    access_token: str | None
    request_id: str
    conversation_id: UUID | None = None


@dataclass(frozen=True)
class ToolAuditRecord:
    tool_name: str
    success: bool
    category: str
    duration_ms: int
    request_id: str


@dataclass(frozen=True)
class ToolDefinition:
    name: ToolName
    version: str
    input_model: type[ToolInput]
    caller_scope_required: bool = True


InputModel = TypeVar("InputModel", bound=ToolInput)
OutputModel = TypeVar("OutputModel", bound=BaseModel)


class ProfInoToolRegistry:
    """Internal allowlist for future runtimes; no public route or network access."""

    def __init__(
        self,
        document_repository: DocumentRepository,
        *,
        enabled: bool = False,
        permission_states: Mapping[str, ToolPermissionState] | None = None,
        max_result_chars: int = 32_000,
    ) -> None:
        self._documents = document_repository
        self._enabled = enabled
        self._max_result_chars = max(1_024, min(max_result_chars, 64_000))
        self._audit: list[ToolAuditRecord] = []
        self._definitions: tuple[ToolDefinition, ...] = (
            ToolDefinition("get_owned_document_metadata", "1", GetOwnedDocumentMetadataInput),
            ToolDefinition("search_owned_documents", "1", SearchOwnedDocumentsInput),
            ToolDefinition("suggest_graph_focus", "1", SuggestGraphFocusInput),
        )
        default_state: ToolPermissionState = "enabled" if enabled else "disabled"
        supplied_states = permission_states or {}
        self._permission_states: dict[str, ToolPermissionState] = {
            definition.name: supplied_states.get(definition.name, default_state)
            for definition in self._definitions
        }

    def definitions(self) -> tuple[ToolDefinition, ...]:
        return self._definitions

    def audit_records(self) -> tuple[ToolAuditRecord, ...]:
        return tuple(self._audit)

    def permission_state(self, name: str) -> ToolPermissionState | None:
        return self._permission_states.get(name)

    def invoke(self, name: str, payload: Mapping[str, object], context: ToolInvocationContext) -> BaseModel:
        definition = next((item for item in self._definitions if item.name == name), None)
        if definition is None:
            raise UnknownToolError()
        permission = self._permission_states[definition.name]
        if permission == "disabled":
            raise ToolDisabledError()
        if permission == "unavailable":
            raise ToolUnavailableError()
        if permission == "denied":
            raise ToolDeniedError()
        started = monotonic()
        success = False
        category = "success"
        try:
            parsed = definition.input_model.model_validate(dict(payload))
            result = self._dispatch(definition.name, parsed, context)
            success = True
            return result
        except ToolBoundaryError as error:
            category = error.category
            raise
        except (ValueError, TypeError):
            category = "invalid_input"
            raise ToolInvalidInputError() from None
        except (DocumentNotFound, DocumentError):
            category = "not_found"
            raise ToolNotFoundError() from None
        finally:
            duration_ms = min(60_000, max(0, int((monotonic() - started) * 1000)))
            self._audit.append(ToolAuditRecord(definition.name, success, category, duration_ms, context.request_id))

    def dispatch(
        self,
        request: ToolCallRequest,
        context: ToolInvocationContext,
        *,
        timeout_seconds: float = 2.0,
    ) -> ToolCallResult:
        """Validate, scope, invoke, and safely project one internal tool call."""

        request_id = request.request_id
        if request.conversation_id is not None and request.conversation_id != context.conversation_id:
            self._record_dispatch_failure(request.tool_name, "denied", request_id)
            return ToolCallResult(
                tool_name=request.tool_name, success=False, category="denied", request_id=request_id,
            )
        if timeout_seconds <= 0:
            self._record_dispatch_failure(request.tool_name, "timeout", request_id)
            return ToolCallResult(
                tool_name=request.tool_name, success=False, category="timeout", request_id=request_id,
            )
        started = monotonic()
        scoped_context = ToolInvocationContext(
            owner=context.owner,
            access_token=context.access_token,
            request_id=request_id,
            conversation_id=context.conversation_id,
        )
        try:
            output = self.invoke(request.tool_name, request.arguments, scoped_context)
            if monotonic() - started > min(timeout_seconds, 10.0):
                raise ToolTimeoutError()
            payload = output.model_dump(mode="json")
            serialized_size = len(json.dumps(payload, separators=(",", ":"), ensure_ascii=False))
            if serialized_size > self._max_result_chars:
                raise ToolResultTooLargeError()
            graph_hint = None
            if isinstance(output, SuggestGraphFocusOutput) and output.suggestion.available:
                graph_hint = output.suggestion.model_dump(mode="json")
            return ToolCallResult(
                tool_name=request.tool_name,
                success=True,
                category="success",
                result=payload,
                graph_focus_hint=graph_hint,
                request_id=request_id,
            )
        except ToolBoundaryError as error:
            category = {
                "tool_disabled": "disabled",
                "tool_unavailable": "unavailable",
                "tool_denied": "denied",
            }.get(error.category, error.category)
            self._record_dispatch_failure(request.tool_name, category, request_id)
            return ToolCallResult(
                tool_name=request.tool_name, success=False, category=category, request_id=request_id,
            )
        except (ValueError, TypeError):
            self._record_dispatch_failure(request.tool_name, "invalid_input", request_id)
            return ToolCallResult(
                tool_name=request.tool_name, success=False, category="invalid_input", request_id=request_id,
            )

    def _record_dispatch_failure(self, name: str, category: str, request_id: str) -> None:
        self._audit.append(ToolAuditRecord(name, False, category, 0, request_id))

    def _dispatch(self, name: ToolName, payload: ToolInput, context: ToolInvocationContext) -> BaseModel:
        if name == "search_owned_documents":
            request = payload if isinstance(payload, SearchOwnedDocumentsInput) else SearchOwnedDocumentsInput.model_validate(payload)
            query = normalize_document_filename(request.query).casefold()
            documents = self._documents.list_owned(owner=context.owner, limit=100, access_token=context.access_token)
            matches = [
                document for document in documents
                if (not request.ready_only or document.status is DocumentStatus.READY)
                and (not query or query in normalize_document_filename(document.original_filename).casefold())
            ][: request.limit]
            return SearchOwnedDocumentsOutput(documents=[OwnedDocumentMetadata.from_record(document) for document in matches])

        request = payload
        document_id = request.document_id if isinstance(request, (GetOwnedDocumentMetadataInput, SuggestGraphFocusInput)) else None
        if document_id is None:
            raise ToolInvalidInputError()
        document = self._documents.get(document_id, owner=context.owner, access_token=context.access_token)
        if document is None or document.status is DocumentStatus.DELETED:
            raise ToolNotFoundError()
        if name == "get_owned_document_metadata":
            return GetOwnedDocumentMetadataOutput.model_validate(OwnedDocumentMetadata.from_record(document).model_dump())
        if document.status is not DocumentStatus.READY:
            return SuggestGraphFocusOutput(suggestion=GraphFocusSuggestion(available=False, reason="document_unavailable"))
        return SuggestGraphFocusOutput(
            suggestion=GraphFocusSuggestion(
                available=True,
                document_filename=normalize_document_filename(document.original_filename),
                source_format=document.content_type.split("/", 1)[-1][:32],
                reason="owned_ready_document",
            )
        )


class ProfInoToolOrchestrator:
    """Bounded internal loop over the existing dispatcher; never a public endpoint."""

    def __init__(
        self,
        dispatcher: ProfInoToolRegistry,
        *,
        limits: ToolExecutionLimits | None = None,
        clock: Callable[[], float] = monotonic,
    ) -> None:
        self._dispatcher = dispatcher
        self._limits = limits or ToolExecutionLimits()
        self._clock = clock

    def execute(
        self,
        calls: Mapping[int, ToolCallRequest] | tuple[ToolCallRequest, ...] | list[ToolCallRequest],
        context: ToolInvocationContext,
        *,
        request_id: str,
        nested_depth: int = 0,
    ) -> ToolLoopResult:
        """Execute calls in supplied order and stop on the first unsafe condition."""

        if nested_depth > self._limits.max_nested_depth:
            return self._failure("limit_exhausted", request_id, 0)
        started = self._clock()
        count = 0
        final_result: dict[str, object] | None = None
        citation_hints: list[dict[str, object]] = []
        graph_focus_hint: dict[str, object] | None = None

        iterable = calls.values() if isinstance(calls, Mapping) else calls
        for call in iterable:
            if count >= self._limits.max_tool_calls:
                return self._failure("limit_exhausted", request_id, count)
            if (self._clock() - started) * 1000 >= self._limits.max_total_time_ms:
                return self._failure("timeout", request_id, count)
            if self._serialized_size(call.arguments) > self._limits.max_arguments_chars:
                return self._failure("arguments_too_large", request_id, count)

            remaining_seconds = max(
                0.001,
                (self._limits.max_total_time_ms - (self._clock() - started) * 1000) / 1000,
            )
            dispatched = self._dispatcher.dispatch(call, context, timeout_seconds=remaining_seconds)
            count += 1
            try:
                safe_call = ToolCallResult.model_validate(dispatched.model_dump())
            except (AttributeError, TypeError, ValueError):
                return self._failure("malformed_result", request_id, count)
            if not safe_call.success:
                category = safe_call.category
                if category == "disabled":
                    return self._failure("disabled", request_id, count)
                if category == "unavailable":
                    return self._failure("unavailable", request_id, count)
                if category in {"unknown_tool", "denied", "invalid_input", "not_found", "provider_unavailable", "timeout", "result_too_large"}:
                    return self._failure(category, request_id, count)
                return self._failure("provider_unavailable", request_id, count)

            if safe_call.result is not None:
                final_result = safe_call.result
            if safe_call.citation_hints:
                citation_hints.extend(safe_call.citation_hints)
            if safe_call.graph_focus_hint is not None:
                graph_focus_hint = safe_call.graph_focus_hint
            if self._serialized_size(final_result) > self._limits.max_result_chars:
                return self._failure("result_too_large", request_id, count)

        return ToolLoopResult(
            success=True,
            category="success",
            result=final_result,
            citation_hints=self._dedupe_hints(citation_hints),
            graph_focus_hint=graph_focus_hint,
            request_id=request_id,
            tool_count=count,
        )

    @staticmethod
    def _serialized_size(value: object) -> int:
        if value is None:
            return 0
        return len(json.dumps(value, default=str, separators=(",", ":"), ensure_ascii=False))

    @staticmethod
    def _dedupe_hints(hints: list[dict[str, object]]) -> list[dict[str, object]]:
        seen: set[str] = set()
        output: list[dict[str, object]] = []
        for hint in hints:
            key = json.dumps(hint, sort_keys=True, default=str, separators=(",", ":"))
            if key not in seen and len(output) < 20:
                seen.add(key)
                output.append(hint)
        return output

    @staticmethod
    def _failure(category: ToolLoopCategory, request_id: str, count: int) -> ToolLoopResult:
        return ToolLoopResult(
            success=False,
            category=category,
            request_id=request_id,
            tool_count=count,
        )


class FakeToolAgent:
    """Deterministic, no-network call planner used only by orchestration tests."""

    def __init__(self, calls: tuple[ToolCallRequest, ...] = ()) -> None:
        self._calls = calls

    def plan(self) -> tuple[ToolCallRequest, ...]:
        return self._calls


def create_tool_registry(document_repository: DocumentRepository, *, enabled: bool = False) -> ProfInoToolRegistry:
    return ProfInoToolRegistry(document_repository, enabled=enabled)


class FakeToolCaller:
    """Deterministic test seam; it has no transport and makes no network calls."""

    def __init__(self, dispatcher: ProfInoToolRegistry) -> None:
        self._dispatcher = dispatcher

    def call(
        self,
        tool_name: str,
        arguments: Mapping[str, object],
        context: ToolInvocationContext,
        *,
        request_id: str = "fake-tool-request",
        conversation_id: UUID | None = None,
    ) -> ToolCallResult:
        request = ToolCallRequest(
            tool_name=tool_name,
            arguments=dict(arguments),
            request_id=request_id,
            conversation_id=conversation_id,
        )
        return self._dispatcher.dispatch(request, context)
