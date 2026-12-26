from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID

import pytest
from pydantic import ValidationError

from packages.domain.document import DocumentOwner, DocumentRecord, DocumentStatus, InMemoryDocumentRepository
from packages.domain.llm import LLMGenerationParameters, LLMMessage, LLMMessageRole, LLMModelIdentifier
from packages.domain.runtime import (
    FakeToolRuntime,
    RuntimeCompletionRequest,
    RuntimeToolCall,
    RuntimeToolCoordinator,
    RuntimeToolExecutionError,
)
from packages.domain.tools import (
    ProfInoToolOrchestrator,
    ProfInoToolRegistry,
    ToolExecutionLimits,
    ToolInvocationContext,
)


OWNER = DocumentOwner(
    principal_type="anonymous",
    principal_id=UUID("11111111-1111-4111-8111-111111111111"),
    session_id=UUID("22222222-2222-4222-8222-222222222222"),
)


def _request() -> RuntimeCompletionRequest:
    return RuntimeCompletionRequest(
        question="Find the research notes.",
        model=LLMModelIdentifier(provider="fake", model="deterministic-v1"),
        parameters=LLMGenerationParameters(max_output_tokens=32),
        messages=[LLMMessage(role=LLMMessageRole.USER, content="Find the research notes.")],
    )


def _context() -> ToolInvocationContext:
    return ToolInvocationContext(owner=OWNER, access_token="internal-only", request_id="context")


def _document() -> DocumentRecord:
    now = datetime.now(timezone.utc)
    return DocumentRecord(
        id=UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"),
        owner=OWNER,
        original_filename="Research Notes.txt",
        storage_path="private/must-not-return.txt",
        content_type="text/plain",
        size_bytes=12,
        checksum_sha256="a" * 64,
        status=DocumentStatus.READY,
        created_at=now,
        updated_at=now,
    )


def _coordinator(*, enabled: bool = True, limits: ToolExecutionLimits | None = None) -> RuntimeToolCoordinator:
    documents = InMemoryDocumentRepository()
    documents.create(_document())
    registry = ProfInoToolRegistry(documents, enabled=enabled)
    return RuntimeToolCoordinator(ProfInoToolOrchestrator(registry, limits=limits))


def test_fake_runtime_final_answer_without_tools_is_unchanged() -> None:
    runtime = FakeToolRuntime(final_answer="No tool was needed.")
    initial = runtime.complete(_request(), request_id="no-tool")
    result = RuntimeToolCoordinator(ProfInoToolOrchestrator(ProfInoToolRegistry(InMemoryDocumentRepository()))).continue_response(
        initial,
        context=_context(),
        request_id="no-tool",
        continuation=lambda response, _: response,
    )

    assert result.model_dump(mode="json") == initial.model_dump(mode="json")
    assert result.tool_calls == []


def test_valid_runtime_tool_request_continues_to_one_final_safe_answer() -> None:
    runtime = FakeToolRuntime(
        tool_calls=(RuntimeToolCall(tool_name="search_owned_documents", arguments={"query": "research", "limit": 1}),),
        final_answer="I found the owned research notes.",
    )
    result = runtime.complete_with_tools(
        _request(), coordinator=_coordinator(), context=_context(), request_id="valid-turn"
    )

    assert result.content == "I found the owned research notes."
    assert result.provider.provider == "fake-runtime"
    assert result.tool_calls == []
    assert "Research Notes.txt" not in result.model_dump_json()
    assert all(secret not in result.model_dump_json() for secret in ("storage_path", "access_token", "owner_id"))


def test_multiple_bounded_calls_are_ordered_and_do_not_leak_intermediate_results() -> None:
    runtime = FakeToolRuntime(
        tool_calls=(
            RuntimeToolCall(tool_name="search_owned_documents", arguments={"query": "research"}),
            RuntimeToolCall(tool_name="suggest_graph_focus", arguments={"document_id": str(_document().id)}),
        ),
        final_answer="The bounded lookup completed.",
    )
    result = runtime.complete_with_tools(
        _request(), coordinator=_coordinator(), context=_context(), request_id="multi-turn"
    )

    assert result.content == "The bounded lookup completed."
    assert result.tool_calls == []
    assert "document_id" not in result.model_dump_json()
    assert "private/must-not-return.txt" not in result.model_dump_json()


@pytest.mark.parametrize("tool_name", ["run_shell", "unknown_tool"])
def test_unknown_runtime_tool_stops_without_fallback(tool_name: str) -> None:
    runtime = FakeToolRuntime(tool_calls=(RuntimeToolCall(tool_name=tool_name),))

    with pytest.raises(RuntimeToolExecutionError) as error:
        runtime.complete_with_tools(
            _request(), coordinator=_coordinator(), context=_context(), request_id="unknown-turn"
        )

    assert error.value.category == "unknown_tool"


def test_disabled_runtime_tool_stops_without_native_fallback() -> None:
    runtime = FakeToolRuntime(tool_calls=(RuntimeToolCall(tool_name="search_owned_documents"),))

    with pytest.raises(RuntimeToolExecutionError) as error:
        runtime.complete_with_tools(
            _request(), coordinator=_coordinator(enabled=False), context=_context(), request_id="disabled-turn"
        )

    assert error.value.category == "disabled"


def test_orchestrator_limits_propagate_as_safe_runtime_errors() -> None:
    runtime = FakeToolRuntime(tool_calls=(RuntimeToolCall(tool_name="search_owned_documents"),))
    coordinator = _coordinator(limits=ToolExecutionLimits(max_tool_calls=0))

    with pytest.raises(RuntimeToolExecutionError) as error:
        runtime.complete_with_tools(_request(), coordinator=coordinator, context=_context(), request_id="limit-turn")

    assert error.value.category == "limit_exhausted"


def test_malformed_runtime_tool_request_is_rejected_before_dispatch() -> None:
    with pytest.raises(ValidationError):
        RuntimeToolCall(tool_name="search_owned_documents", arguments={"owner_id": "forbidden"}, extra="nope")


def test_fake_runtime_output_and_audit_records_are_deterministic() -> None:
    first_coordinator = _coordinator()
    second_coordinator = _coordinator()
    runtime = FakeToolRuntime(tool_calls=(RuntimeToolCall(tool_name="search_owned_documents"),))

    first = runtime.complete_with_tools(_request(), coordinator=first_coordinator, context=_context(), request_id="stable")
    second = runtime.complete_with_tools(_request(), coordinator=second_coordinator, context=_context(), request_id="stable")

    assert first.model_dump(mode="json") == second.model_dump(mode="json")
    first_audit = first_coordinator._orchestrator._dispatcher.audit_records()
    second_audit = second_coordinator._orchestrator._dispatcher.audit_records()
    assert [(record.tool_name, record.success, record.category, record.request_id) for record in first_audit] == [
        ("search_owned_documents", True, "success", "stable:tool:1")
    ]
    assert [(record.tool_name, record.success, record.category, record.request_id) for record in second_audit] == [
        ("search_owned_documents", True, "success", "stable:tool:1")
    ]
