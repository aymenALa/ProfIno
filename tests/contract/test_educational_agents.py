from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID

import pytest
from pydantic import ValidationError

from packages.domain.document import DocumentOwner, DocumentRecord, DocumentStatus, InMemoryDocumentRepository
from packages.domain.educational_agents import (
    AgentRequest,
    AgentTreeLimits,
    EducationalAgentTreeError,
    FakeEducationalAgentTree,
    SupervisorPlan,
    validate_agent_transition,
    validate_supervisor_plan,
)
from packages.domain.llm import LLMModelIdentifier
from packages.domain.tools import ProfInoToolOrchestrator, ProfInoToolRegistry, ToolInvocationContext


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


def _document(owner: DocumentOwner, filename: str = "Research Notes.txt") -> DocumentRecord:
    now = datetime.now(timezone.utc)
    return DocumentRecord(
        id=UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"),
        owner=owner,
        original_filename=filename,
        storage_path="private/must-not-return.txt",
        content_type="text/plain",
        size_bytes=12,
        checksum_sha256="a" * 64,
        status=DocumentStatus.READY,
        created_at=now,
        updated_at=now,
    )


def _request(*, complexity: str = "simple", context: str = "controlled evidence") -> AgentRequest:
    return AgentRequest(
        question="Explain the research notes.",
        controlled_context=context,
        complexity=complexity,
        citations=[
            {
                "ordinal": 0,
                "source_format": "txt",
                "document_filename": "Research Notes.txt",
                "page_number": 1,
                "final_score": 0.8,
            }
        ],
    )


def _tree(*, owner: DocumentOwner = OWNER, enabled: bool = True, **kwargs) -> FakeEducationalAgentTree:
    documents = InMemoryDocumentRepository()
    documents.create(_document(OWNER))
    registry = ProfInoToolRegistry(documents, enabled=True)
    return FakeEducationalAgentTree(
        ProfInoToolOrchestrator(registry),
        enabled=enabled,
        **kwargs,
    )


def _context(owner: DocumentOwner = OWNER) -> ToolInvocationContext:
    return ToolInvocationContext(owner=owner, access_token="internal-only", request_id="agent-test")


def test_valid_simple_and_complex_supervisor_flows_are_deterministic() -> None:
    tree = _tree()

    simple = tree.run(_request(), _context(), request_id="simple")
    complex_result = tree.run(_request(complexity="complex"), _context(), request_id="complex")
    repeated = tree.run(_request(complexity="complex"), _context(), request_id="complex")

    assert simple.error_category is None
    assert simple.educational_mode == "tutor"
    assert simple.agent_steps == 2
    assert complex_result.educational_mode == "verification"
    assert complex_result.agent_steps == 3
    assert complex_result.model_dump(mode="json") == repeated.model_dump(mode="json")
    assert "controlled evidence" not in complex_result.model_dump_json()


def test_tree_is_disabled_by_default_and_returns_safe_category() -> None:
    result = _tree(enabled=False).run(_request(), _context(), request_id="disabled")

    assert result.error_category == "tree_disabled"
    assert result.answer is None
    assert "internal-only" not in result.model_dump_json()


def test_unknown_roles_and_invalid_transitions_are_rejected() -> None:
    with pytest.raises(ValidationError):
        AgentRequest(question="x", role="unknown")
    with pytest.raises(EducationalAgentTreeError) as transition_error:
        validate_agent_transition("retrieval", "tutor")
    with pytest.raises(EducationalAgentTreeError) as recursive_error:
        validate_supervisor_plan(SupervisorPlan(steps=["retrieval", "supervisor"], supervisor_depth=0))

    assert transition_error.value.category == "invalid_transition"
    assert recursive_error.value.category == "invalid_transition"


def test_step_context_result_citation_and_timeout_limits_fail_safely() -> None:
    assert _tree(limits=AgentTreeLimits(max_steps=2)).run(
        _request(complexity="complex"), _context(), request_id="steps"
    ).error_category == "step_limit_exhausted"
    assert _tree(limits=AgentTreeLimits(max_context_chars=1_024)).run(
        _request(context="x" * 2_000), _context(), request_id="context"
    ).error_category == "context_too_large"
    assert _tree(limits=AgentTreeLimits(max_citations=0)).run(
        _request(), _context(), request_id="citations"
    ).error_category == "citation_limit_exceeded"
    large_citations = [
        {
            "ordinal": index,
            "source_format": "txt",
            "document_filename": "Research Notes.txt",
            "section": "x" * 500,
            "final_score": 0.8,
        }
        for index in range(20)
    ]
    large_result = _tree(limits=AgentTreeLimits(max_result_chars=1_024)).run(
        AgentRequest(question="Explain the notes.", citations=large_citations),
        _context(),
        request_id="result",
    )
    assert large_result.error_category == "result_too_large"

    ticks = iter((0.0, 2.0))
    timed = _tree(limits=AgentTreeLimits(max_total_time_ms=1_000, max_context_chars=10_000), clock=lambda: next(ticks))
    assert timed.run(_request(), _context(), request_id="timeout").error_category == "timeout"


def test_verifier_rejection_returns_no_answer_or_citations() -> None:
    result = _tree(verifier_passes=False).run(_request(complexity="complex"), _context(), request_id="reject")

    assert result.error_category == "verification_failed"
    assert result.answer is None
    assert result.citations == []


def test_retrieval_is_caller_scoped_and_foreign_metadata_is_not_exposed() -> None:
    documents = InMemoryDocumentRepository()
    documents.create(_document(OTHER, "Private Other Owner.txt"))
    registry = ProfInoToolRegistry(documents, enabled=True)
    tree = FakeEducationalAgentTree(ProfInoToolOrchestrator(registry), enabled=True)

    result = tree.run(_request(), _context(OWNER), request_id="ownership")

    assert result.error_category is None
    assert "Private Other Owner.txt" not in result.model_dump_json()
    assert "owner_id" not in result.model_dump_json()
    assert "storage_path" not in result.model_dump_json()


def test_agent_contract_does_not_expose_provider_or_graph_secrets() -> None:
    payload = _tree().run(_request(), _context(), request_id="safe").model_dump_json()

    for forbidden in ("access_token", "refresh_token", "storage_path", "owner_id", "graph_id", "prompt", "raw_result"):
        assert forbidden not in payload
    assert "luna" not in payload.lower()
    assert LLMModelIdentifier(provider="fake", model="deterministic-v1").model_dump_json() not in payload
