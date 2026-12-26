from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID

import pytest

from packages.domain.document import DocumentOwner, DocumentRecord, DocumentStatus, InMemoryDocumentRepository
from packages.domain.tools import (
    FakeToolCaller,
    FakeToolAgent,
    ProfInoToolRegistry,
    ToolCallRequest,
    ToolDisabledError,
    ToolExecutionLimits,
    ToolInvocationContext,
    ToolInvalidInputError,
    ToolNotFoundError,
    ProfInoToolOrchestrator,
    ToolCallResult,
    UnknownToolError,
)


OWNER = DocumentOwner(
    principal_type="anonymous",
    principal_id=UUID("11111111-1111-4111-8111-111111111111"),
    session_id=UUID("22222222-2222-4222-8222-222222222222"),
)
OTHER = DocumentOwner(
    principal_type="anonymous",
    principal_id=UUID("33333333-3333-4333-8333-333333333333"),
    session_id=UUID("44444444-4444-4444-8444-444444444444"),
)


def document(owner: DocumentOwner, document_id: str, filename: str, status: DocumentStatus = DocumentStatus.READY) -> DocumentRecord:
    now = datetime.now(timezone.utc)
    return DocumentRecord(
        id=UUID(document_id), owner=owner, original_filename=filename,
        storage_path="documents/private/never-return.txt", content_type="text/plain", size_bytes=12,
        checksum_sha256="a" * 64, status=status, created_at=now, updated_at=now,
    )


def context(owner: DocumentOwner = OWNER) -> ToolInvocationContext:
    return ToolInvocationContext(owner=owner, access_token="internal-only", request_id="tool-test")


def test_registry_is_allowlisted_deterministic_and_disabled_by_default() -> None:
    registry = ProfInoToolRegistry(InMemoryDocumentRepository())
    assert [definition.name for definition in registry.definitions()] == [
        "get_owned_document_metadata", "search_owned_documents", "suggest_graph_focus"
    ]
    with pytest.raises(ToolDisabledError):
        registry.invoke("search_owned_documents", {"query": "notes"}, context())


def test_owned_search_and_metadata_are_bounded_and_safe() -> None:
    documents = InMemoryDocumentRepository()
    documents.create(document(OWNER, "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa", "  Research Notes.txt  "))
    documents.create(document(OWNER, "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb", "Other.txt", DocumentStatus.UPLOADED))
    registry = ProfInoToolRegistry(documents, enabled=True)

    result = registry.invoke("search_owned_documents", {"query": "research", "limit": 1}, context())
    assert len(result.documents) == 1
    assert result.documents[0].original_filename == "Research Notes.txt"
    assert "storage_path" not in result.model_dump()
    metadata = registry.invoke("get_owned_document_metadata", {"document_id": result.documents[0].document_id}, context())
    assert metadata.original_filename == "Research Notes.txt"
    assert "owner" not in metadata.model_dump()
    assert "content" not in metadata.model_dump()


def test_cross_owner_access_is_denied_and_graph_focus_is_safe() -> None:
    documents = InMemoryDocumentRepository()
    document_id = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
    documents.create(document(OTHER, document_id, "Other owner.txt"))
    registry = ProfInoToolRegistry(documents, enabled=True)
    with pytest.raises(ToolNotFoundError):
        registry.invoke("get_owned_document_metadata", {"document_id": document_id}, context(OWNER))
    with pytest.raises(ToolNotFoundError):
        registry.invoke("suggest_graph_focus", {"document_id": document_id}, context(OWNER))
    suggestion = registry.invoke("suggest_graph_focus", {"document_id": document_id}, context(OTHER))
    assert suggestion.suggestion.available is True
    assert "graph" not in suggestion.model_dump()
    assert "owner" not in suggestion.model_dump()
    assert "storage_path" not in suggestion.model_dump()


def test_invalid_unknown_and_audit_safe_failures() -> None:
    registry = ProfInoToolRegistry(InMemoryDocumentRepository(), enabled=True)
    with pytest.raises(UnknownToolError):
        registry.invoke("run_shell", {}, context())
    with pytest.raises(ToolInvalidInputError):
        registry.invoke("search_owned_documents", {"query": "x", "owner_id": "forbidden"}, context())
    assert registry.audit_records()[-1].request_id == "tool-test"
    assert registry.audit_records()[-1].category == "invalid_input"
    assert not hasattr(registry.audit_records()[-1], "arguments")


def test_dispatch_returns_safe_result_for_enabled_owned_call() -> None:
    documents = InMemoryDocumentRepository()
    documents.create(document(OWNER, "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa", "Research.txt"))
    registry = ProfInoToolRegistry(documents, enabled=True)
    request = ToolCallRequest(
        tool_name="search_owned_documents",
        arguments={"query": "research", "limit": 1},
        request_id="dispatch-1",
    )

    result = registry.dispatch(request, context())

    assert result.success is True
    assert result.category == "success"
    assert result.request_id == "dispatch-1"
    assert result.result is not None
    assert "storage_path" not in result.model_dump_json()
    assert "owner" not in result.model_dump_json()
    assert registry.audit_records()[-1].request_id == "dispatch-1"


def test_dispatch_maps_unknown_disabled_unavailable_and_denied_safely() -> None:
    request = ToolCallRequest(tool_name="run_shell", arguments={}, request_id="unknown")
    disabled = ProfInoToolRegistry(InMemoryDocumentRepository())
    unavailable = ProfInoToolRegistry(
        InMemoryDocumentRepository(),
        enabled=True,
        permission_states={"search_owned_documents": "unavailable"},
    )
    denied = ProfInoToolRegistry(
        InMemoryDocumentRepository(),
        enabled=True,
        permission_states={"search_owned_documents": "denied"},
    )

    assert disabled.dispatch(
        ToolCallRequest(tool_name="search_owned_documents", arguments={}, request_id="disabled"), context()
    ).category == "disabled"
    assert unavailable.dispatch(
        ToolCallRequest(tool_name="search_owned_documents", arguments={}, request_id="unavailable"), context()
    ).category == "unavailable"
    assert denied.dispatch(
        ToolCallRequest(tool_name="search_owned_documents", arguments={}, request_id="denied"), context()
    ).category == "denied"
    assert disabled.dispatch(request, context()).category == "unknown_tool"


def test_dispatch_rejects_malformed_input_and_foreign_conversation_scope() -> None:
    registry = ProfInoToolRegistry(InMemoryDocumentRepository(), enabled=True)
    malformed = registry.dispatch(
        ToolCallRequest(
            tool_name="search_owned_documents",
            arguments={"owner_id": "forbidden"},
            request_id="malformed",
        ),
        context(),
    )
    foreign_scope = registry.dispatch(
        ToolCallRequest(
            tool_name="search_owned_documents",
            arguments={},
            request_id="foreign-scope",
            conversation_id=UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"),
        ),
        context(),
    )

    assert malformed.category == "invalid_input"
    assert foreign_scope.category == "denied"
    assert "owner_id" not in malformed.model_dump_json()


def test_dispatch_enforces_timeout_and_result_size_without_provider_calls() -> None:
    documents = InMemoryDocumentRepository()
    for index in range(20):
        documents.create(document(OWNER, f"{index + 1:08d}-aaaa-4aaa-8aaa-aaaaaaaaaaaa", f"Research {index}.txt"))
    registry = ProfInoToolRegistry(documents, enabled=True, max_result_chars=1_024)

    timeout = registry.dispatch(
        ToolCallRequest(tool_name="search_owned_documents", arguments={}, request_id="timeout"),
        context(),
        timeout_seconds=0,
    )
    oversized = registry.dispatch(
        ToolCallRequest(tool_name="search_owned_documents", arguments={"limit": 20}, request_id="large"),
        context(),
    )

    assert timeout.category == "timeout"
    assert oversized.category == "result_too_large"
    assert timeout.result is None and oversized.result is None


def test_fake_tool_caller_is_deterministic_and_has_no_transport() -> None:
    documents = InMemoryDocumentRepository()
    documents.create(document(OWNER, "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa", "Research.txt"))
    caller = FakeToolCaller(ProfInoToolRegistry(documents, enabled=True))

    first = caller.call("suggest_graph_focus", {"document_id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"}, context())
    second = caller.call("suggest_graph_focus", {"document_id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"}, context())

    assert first == second
    assert first.success is True
    assert first.graph_focus_hint == {
        "available": True,
        "document_filename": "Research.txt",
        "source_format": "plain",
        "reason": "owned_ready_document",
    }
    assert "access_token" not in first.model_dump_json()
    assert "storage_path" not in first.model_dump_json()


def test_orchestrator_supports_zero_one_and_ordered_multiple_calls() -> None:
    documents = InMemoryDocumentRepository()
    documents.create(document(OWNER, "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa", "Research.txt"))
    registry = ProfInoToolRegistry(documents, enabled=True)
    orchestrator = ProfInoToolOrchestrator(registry)

    empty = orchestrator.execute([], context(), request_id="zero")
    one = orchestrator.execute(
        [ToolCallRequest(tool_name="search_owned_documents", arguments={}, request_id="one")],
        context(), request_id="one-turn",
    )
    many = orchestrator.execute(
        [
            ToolCallRequest(tool_name="search_owned_documents", arguments={}, request_id="first"),
            ToolCallRequest(
                tool_name="suggest_graph_focus",
                arguments={"document_id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"},
                request_id="second",
            ),
        ],
        context(), request_id="many-turn",
    )

    assert empty.success is True and empty.tool_count == 0
    assert one.success is True and one.tool_count == 1
    assert many.success is True and many.tool_count == 2
    assert many.graph_focus_hint is not None
    assert many.graph_focus_hint["document_filename"] == "Research.txt"


def test_orchestrator_stops_at_call_count_and_nested_depth_limits() -> None:
    registry = ProfInoToolRegistry(InMemoryDocumentRepository(), enabled=True)
    orchestrator = ProfInoToolOrchestrator(registry, limits=ToolExecutionLimits(max_tool_calls=1))
    calls = [
        ToolCallRequest(tool_name="search_owned_documents", arguments={}, request_id="first"),
        ToolCallRequest(tool_name="search_owned_documents", arguments={}, request_id="second"),
    ]

    limited = orchestrator.execute(calls, context(), request_id="limited")
    nested = orchestrator.execute(calls[:1], context(), request_id="nested", nested_depth=2)

    assert limited.category == "limit_exhausted"
    assert limited.tool_count == 1
    assert nested.category == "limit_exhausted"
    assert nested.tool_count == 0


def test_orchestrator_enforces_argument_and_total_time_limits() -> None:
    registry = ProfInoToolRegistry(InMemoryDocumentRepository(), enabled=True)
    argument_limited = ProfInoToolOrchestrator(
        registry, limits=ToolExecutionLimits(max_arguments_chars=128)
    )
    argument_result = argument_limited.execute(
        [ToolCallRequest(tool_name="search_owned_documents", arguments={"query": "x" * 200}, request_id="args")],
        context(), request_id="args-turn",
    )

    ticks = iter((0.0, 1.0))
    time_limited = ProfInoToolOrchestrator(
        registry,
        limits=ToolExecutionLimits(max_total_time_ms=100),
        clock=lambda: next(ticks),
    )
    timeout_result = time_limited.execute(
        [ToolCallRequest(tool_name="search_owned_documents", arguments={}, request_id="late")],
        context(), request_id="time-turn",
    )

    assert argument_result.category == "arguments_too_large"
    assert timeout_result.category == "timeout"


def test_orchestrator_enforces_result_limit_without_leaking_intermediate_data() -> None:
    documents = InMemoryDocumentRepository()
    for index in range(20):
        documents.create(document(OWNER, f"{index + 1:08d}-aaaa-4aaa-8aaa-aaaaaaaaaaaa", f"Research {index}.txt"))
    registry = ProfInoToolRegistry(documents, enabled=True)
    orchestrator = ProfInoToolOrchestrator(
        registry, limits=ToolExecutionLimits(max_result_chars=1_024)
    )

    result = orchestrator.execute(
        [ToolCallRequest(tool_name="search_owned_documents", arguments={"limit": 20}, request_id="large")],
        context(), request_id="large-turn",
    )

    assert result.category == "result_too_large"
    assert result.result is None
    assert "storage_path" not in result.model_dump_json()
    assert "access_token" not in result.model_dump_json()


def test_orchestrator_stops_on_permission_unknown_and_cross_owner_failures() -> None:
    registry = ProfInoToolRegistry(InMemoryDocumentRepository())
    orchestrator = ProfInoToolOrchestrator(registry)
    disabled = orchestrator.execute(
        [ToolCallRequest(tool_name="search_owned_documents", arguments={}, request_id="disabled")],
        context(), request_id="disabled-turn",
    )
    unknown = orchestrator.execute(
        [ToolCallRequest(tool_name="run_shell", arguments={}, request_id="unknown")],
        context(), request_id="unknown-turn",
    )
    foreign_documents = InMemoryDocumentRepository()
    foreign_documents.create(document(OTHER, "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa", "Private.txt"))
    foreign = ProfInoToolOrchestrator(ProfInoToolRegistry(foreign_documents, enabled=True)).execute(
        [ToolCallRequest(
            tool_name="get_owned_document_metadata",
            arguments={"document_id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"},
            request_id="foreign",
        )],
        context(), request_id="foreign-turn",
    )

    assert disabled.category == "disabled"
    assert unknown.category == "unknown_tool"
    assert foreign.category == "not_found"
    assert foreign.result is None


def test_orchestrator_handles_malformed_dispatch_result_and_fake_agent_is_deterministic() -> None:
    class MalformedDispatcher:
        def dispatch(self, request, context, *, timeout_seconds):
            return object()

    malformed = ProfInoToolOrchestrator(MalformedDispatcher()).execute(
        [ToolCallRequest(tool_name="search_owned_documents", arguments={}, request_id="bad")],
        context(), request_id="malformed-turn",
    )
    agent = FakeToolAgent((ToolCallRequest(tool_name="search_owned_documents", arguments={}, request_id="fake"),))

    assert malformed.category == "malformed_result"
    assert agent.plan() == agent.plan()
    assert agent.plan()[0].tool_name == "search_owned_documents"
    assert "arguments" not in malformed.model_dump_json()
