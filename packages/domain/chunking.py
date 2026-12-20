from __future__ import annotations

import hashlib
import re
from typing import Literal, Protocol
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .extraction import ExtractedDocument


DEFAULT_CHUNK_SIZE = 1_200
DEFAULT_CHUNK_OVERLAP = 200
DEFAULT_MAX_CHUNKS = 10_000
DEFAULT_MAX_CHUNK_SIZE = 4_000
DEFAULT_MIN_CHUNK_SIZE = 1


class ChunkingRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    extracted_document: ExtractedDocument
    chunk_size: int = Field(default=DEFAULT_CHUNK_SIZE, gt=0)
    overlap: int = Field(default=DEFAULT_CHUNK_OVERLAP, ge=0)
    max_chunks: int = Field(default=DEFAULT_MAX_CHUNKS, gt=0)
    max_chunk_size: int = Field(default=DEFAULT_MAX_CHUNK_SIZE, gt=0)
    min_chunk_size: int = Field(default=DEFAULT_MIN_CHUNK_SIZE, gt=0)
    request_id: str | None = Field(default=None, min_length=1, max_length=128)

    @model_validator(mode="after")
    def validate_configuration(self) -> ChunkingRequest:
        if self.overlap >= self.chunk_size:
            raise ValueError("overlap must be smaller than chunk_size")
        if self.chunk_size > self.max_chunk_size:
            raise ValueError("chunk_size must not exceed max_chunk_size")
        if self.min_chunk_size > self.chunk_size:
            raise ValueError("min_chunk_size must not exceed chunk_size")
        return self


class ChunkMetadata(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_id: UUID
    chunk_id: str = Field(min_length=1, max_length=128)
    ordinal: int = Field(ge=0)
    page_number: int | None = Field(default=None, ge=1)
    section: str | None = Field(default=None, min_length=1, max_length=512)
    start_char: int = Field(ge=0)
    end_char: int = Field(ge=0)
    source_format: Literal["pdf", "text", "markdown", "docx"]
    character_count: int = Field(ge=1)
    content_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class DocumentChunk(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content: str = Field(min_length=1)
    metadata: ChunkMetadata


class ChunkingError(Exception):
    status_code = 422
    error_code = "CHUNKING_FAILED"
    message = "The extracted document could not be chunked."
    retryable = False


class EmptyExtractedDocumentError(ChunkingError):
    error_code = "CHUNKING_EMPTY_DOCUMENT"
    message = "The extracted document is empty."


class InvalidChunkConfigurationError(ChunkingError):
    error_code = "CHUNKING_INVALID_CONFIGURATION"
    message = "The chunking configuration is invalid."


class ChunkLimitExceededError(ChunkingError):
    error_code = "CHUNKING_LIMIT_EXCEEDED"
    message = "The document produces too many chunks."


class MalformedProvenanceError(ChunkingError):
    error_code = "CHUNKING_MALFORMED_PROVENANCE"
    message = "The extracted document provenance is invalid."


class UnsupportedExtractedRepresentationError(ChunkingError):
    error_code = "CHUNKING_UNSUPPORTED_REPRESENTATION"
    message = "The extracted document representation is unsupported."


class InternalChunkingError(ChunkingError):
    status_code = 500
    error_code = "CHUNKING_INTERNAL_ERROR"
    message = "The document could not be chunked."
    retryable = True


class DocumentChunker(Protocol):
    def chunk(self, request: ChunkingRequest) -> list[DocumentChunk]: ...


def _heading_before(text: str, position: int) -> str | None:
    headings = re.findall(r"(?m)^\s{0,3}#{1,6}\s+(.+?)\s*$", text[:position])
    return headings[-1].strip() if headings else None


def _trimmed_span(text: str, start: int, end: int) -> tuple[int, int, str] | None:
    fragment = text[start:end]
    left_trimmed = len(fragment) - len(fragment.lstrip())
    right_trimmed = len(fragment.rstrip())
    actual_start = start + left_trimmed
    actual_end = start + right_trimmed
    if actual_start >= actual_end:
        return None
    return actual_start, actual_end, text[actual_start:actual_end]


class DeterministicDocumentChunker(DocumentChunker):
    """Page-aware, paragraph-preferring character chunker with bounded overlap."""

    def chunk(self, request: ChunkingRequest) -> list[DocumentChunk]:
        document = request.extracted_document
        text = document.text
        if not text or not text.strip():
            raise EmptyExtractedDocumentError()
        if document.metadata.format not in {"pdf", "text", "markdown", "docx"}:
            raise UnsupportedExtractedRepresentationError()
        if document.metadata.character_count != len(text):
            raise MalformedProvenanceError()

        chunks: list[DocumentChunk] = []
        page_parts = text.split("\f")
        page_start = 0
        has_page_boundaries = "\f" in text or document.metadata.page_count is not None
        for index, page_text in enumerate(page_parts):
            page_number = index + 1 if has_page_boundaries else None
            if not page_text.strip():
                page_start += len(page_text) + (1 if index < len(page_parts) - 1 else 0)
                continue
            start = 0
            while start < len(page_text):
                proposed_end = min(start + request.chunk_size, len(page_text))
                if proposed_end < len(page_text):
                    boundary = page_text.rfind("\n\n", start + request.min_chunk_size, proposed_end + 1)
                    if boundary > start + request.min_chunk_size:
                        proposed_end = boundary
                span = _trimmed_span(page_text, start, proposed_end)
                if span is None:
                    start = proposed_end
                    continue
                actual_start, actual_end, content = span
                if len(content) > request.max_chunk_size:
                    content = content[: request.max_chunk_size]
                    actual_end = actual_start + len(content)
                chunk_id = hashlib.sha256(
                    f"{document.metadata.document_id}:{len(chunks)}:{page_start + actual_start}:{page_start + actual_end}:{content}".encode(
                        "utf-8"
                    )
                ).hexdigest()
                chunks.append(
                    DocumentChunk(
                        content=content,
                        metadata=ChunkMetadata(
                            document_id=document.metadata.document_id,
                            chunk_id=chunk_id,
                            ordinal=len(chunks),
                            page_number=page_number,
                            section=_heading_before(page_text, actual_start)
                            or _heading_before(page_text, actual_end),
                            start_char=page_start + actual_start,
                            end_char=page_start + actual_end,
                            source_format=document.metadata.format,
                            character_count=len(content),
                            content_sha256=hashlib.sha256(content.encode("utf-8")).hexdigest(),
                        ),
                    )
                )
                if len(chunks) > request.max_chunks:
                    raise ChunkLimitExceededError()
                if proposed_end >= len(page_text):
                    break
                next_start = proposed_end - request.overlap
                start = next_start if next_start > start else proposed_end
            page_start += len(page_text) + (1 if index < len(page_parts) - 1 else 0)
        if not chunks:
            raise EmptyExtractedDocumentError()
        return chunks


class DocumentChunkingService:
    def __init__(
        self,
        chunker: DocumentChunker | None = None,
        *,
        chunk_size: int = DEFAULT_CHUNK_SIZE,
        overlap: int = DEFAULT_CHUNK_OVERLAP,
        max_chunks: int = DEFAULT_MAX_CHUNKS,
        max_chunk_size: int = DEFAULT_MAX_CHUNK_SIZE,
        min_chunk_size: int = DEFAULT_MIN_CHUNK_SIZE,
    ) -> None:
        if (
            chunk_size <= 0
            or overlap < 0
            or overlap >= chunk_size
            or max_chunks <= 0
            or max_chunk_size <= 0
            or chunk_size > max_chunk_size
            or min_chunk_size <= 0
            or min_chunk_size > chunk_size
        ):
            raise InvalidChunkConfigurationError()
        self._chunker = chunker or DeterministicDocumentChunker()
        self._defaults = {
            "chunk_size": chunk_size,
            "overlap": overlap,
            "max_chunks": max_chunks,
            "max_chunk_size": max_chunk_size,
            "min_chunk_size": min_chunk_size,
        }

    def chunk(self, request: ChunkingRequest) -> list[DocumentChunk]:
        try:
            return self._chunker.chunk(request)
        except ChunkingError:
            raise
        except Exception:
            raise InternalChunkingError() from None

    def chunk_document(
        self, extracted_document: ExtractedDocument, *, request_id: str | None = None
    ) -> list[DocumentChunk]:
        return self.chunk(
            ChunkingRequest(
                extracted_document=extracted_document,
                request_id=request_id,
                **self._defaults,
            )
        )
