from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID

import pytest
from pydantic import ValidationError

from packages.domain.chunking import (
    ChunkLimitExceededError,
    ChunkingRequest,
    DeterministicDocumentChunker,
    DocumentChunkingService,
    EmptyExtractedDocumentError,
    InvalidChunkConfigurationError,
    MalformedProvenanceError,
)
from packages.domain.extraction import ExtractedDocument, ExtractionMetadata


DOCUMENT_ID = UUID("88888888-8888-4888-8888-888888888888")


def extracted(text: str, *, format: str = "markdown", page_count: int | None = None) -> ExtractedDocument:
    return ExtractedDocument(
        text=text,
        metadata=ExtractionMetadata(
            document_id=DOCUMENT_ID,
            content_type="text/markdown" if format == "markdown" else "text/plain",
            format=format,
            page_count=page_count,
            character_count=len(text),
            byte_count=len(text.encode("utf-8")),
            status="ready",
            truncated=False,
            extracted_at=datetime.now(timezone.utc),
        ),
    )


def test_short_document_has_stable_provenance_and_id() -> None:
    request = ChunkingRequest(
        extracted_document=extracted("# Intro\n\nHello world"), chunk_size=100, overlap=0
    )
    first = DeterministicDocumentChunker().chunk(request)
    second = DeterministicDocumentChunker().chunk(request)

    assert len(first) == 1
    assert first == second
    assert first[0].metadata.section == "Intro"
    assert first[0].metadata.start_char == 0
    assert first[0].metadata.end_char == len(first[0].content)
    assert len(first[0].metadata.content_sha256) == 64


def test_chunking_prefers_paragraphs_and_keeps_order_without_empty_chunks() -> None:
    text = "First paragraph has enough words.\n\nSecond paragraph follows here.\n\nThird paragraph ends."
    chunks = DocumentChunkingService().chunk_document(extracted(text), request_id="test-chunking")
    assert [chunk.metadata.ordinal for chunk in chunks] == list(range(len(chunks)))
    assert all(chunk.content.strip() for chunk in chunks)
    assert "First paragraph" in " ".join(chunk.content for chunk in chunks)
    assert chunks[-1].metadata.end_char <= len(text)


def test_long_paragraphs_are_bounded_and_overlap_is_controlled() -> None:
    text = " ".join(f"word{i}" for i in range(80))
    chunks = DeterministicDocumentChunker().chunk(
        ChunkingRequest(
            extracted_document=extracted(text, format="text"),
            chunk_size=40,
            overlap=8,
            max_chunk_size=50,
        )
    )
    assert len(chunks) > 1
    assert all(len(chunk.content) <= 50 for chunk in chunks)
    assert any(
        set(previous.content.split()) & set(current.content.split())
        for previous, current in zip(chunks, chunks[1:])
    )


def test_page_boundaries_and_unicode_are_preserved() -> None:
    chunks = DeterministicDocumentChunker().chunk(
        ChunkingRequest(
            extracted_document=extracted(
                "café 日本語 😀\fSecond page", format="text", page_count=2
            ),
            chunk_size=100,
            overlap=0,
        )
    )
    assert [chunk.metadata.page_number for chunk in chunks] == [1, 2]
    assert "café 日本語 😀" in chunks[0].content
    assert all("\f" not in chunk.content for chunk in chunks)


def test_empty_document_and_chunk_limit_are_safe_errors() -> None:
    with pytest.raises(EmptyExtractedDocumentError):
        DocumentChunkingService().chunk_document(extracted(" \n\t"))
    with pytest.raises(ChunkLimitExceededError):
        DeterministicDocumentChunker().chunk(
            ChunkingRequest(
                extracted_document=extracted("a " * 100),
                chunk_size=5,
                overlap=0,
                max_chunks=1,
            )
        )


def test_invalid_chunk_configuration_is_rejected() -> None:
    with pytest.raises(ValidationError, match="overlap must be smaller"):
        ChunkingRequest(extracted_document=extracted("content"), chunk_size=10, overlap=10)
    with pytest.raises(ValidationError, match="must not exceed max_chunk_size"):
        ChunkingRequest(
            extracted_document=extracted("content"),
            chunk_size=20,
            overlap=0,
            max_chunk_size=10,
        )


def test_chunk_request_rejects_undeclared_fields() -> None:
    with pytest.raises(ValidationError):
        ChunkingRequest(extracted_document=extracted("content"), prompt="not allowed")


def test_service_rejects_invalid_defaults_and_malformed_provenance() -> None:
    with pytest.raises(InvalidChunkConfigurationError):
        DocumentChunkingService(chunk_size=10, overlap=10)
    malformed = extracted("content")
    malformed.metadata.character_count = 99
    with pytest.raises(MalformedProvenanceError):
        DocumentChunkingService().chunk_document(malformed)
