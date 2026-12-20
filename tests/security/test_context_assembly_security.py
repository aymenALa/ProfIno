from __future__ import annotations

from uuid import UUID

from packages.domain.context import ContextAssemblyRequest, DeterministicContextAssembler
from packages.domain.retrieval import FusedRetrievalResult, RetrievalProvenance, RetrievalSearchMode


def test_context_serialization_contains_provenance_but_no_credentials_or_storage_paths() -> None:
    result = FusedRetrievalResult(
        content="safe indexed text",
        provenance=RetrievalProvenance(
            document_id=UUID("33333333-3333-4333-8333-333333333333"),
            chunk_id=UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"),
            chunk_key="chunk-0",
            ordinal=0,
            source_format="text",
            content_sha256="a" * 64,
            start_offset=0,
            end_offset=17,
        ),
        final_score=0.8,
        sources=(RetrievalSearchMode.KEYWORD,),
    )
    assembled = DeterministicContextAssembler().assemble(
        ContextAssemblyRequest(query="safe query", retrieval_results=[result])
    )
    serialized = assembled.model_dump_json()

    assert "access_token" not in serialized
    assert "refresh_token" not in serialized
    assert "authorization" not in serialized.lower()
    assert "service_role" not in serialized
    assert "storage_path" not in serialized
    assert "safe indexed text" in serialized


def test_context_assembly_is_local_and_does_not_require_provider_material() -> None:
    assert DeterministicContextAssembler().assemble(
        ContextAssemblyRequest(query="local", retrieval_results=[])
    ).diagnostics.selected_chunk_count == 0
