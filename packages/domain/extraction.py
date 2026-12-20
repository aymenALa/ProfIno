from __future__ import annotations

import re
import unicodedata
from datetime import datetime
from typing import Literal
from typing import Protocol
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


DEFAULT_MAX_INPUT_BYTES = 100 * 1024 * 1024
DEFAULT_MAX_EXTRACTED_TEXT_CHARS = 5_000_000
EXTRACTOR_VERSION = "profino-extraction-v1"


class ExtractionRequest(BaseModel):
    """Internal extraction input; it is never an HTTP or log serialization model."""

    model_config = ConfigDict(extra="forbid")

    document_id: UUID
    original_filename: str = Field(min_length=1, max_length=255)
    content_type: str = Field(min_length=1, max_length=255)
    content: bytes
    max_input_bytes: int = Field(default=DEFAULT_MAX_INPUT_BYTES, gt=0)
    max_output_chars: int = Field(default=DEFAULT_MAX_EXTRACTED_TEXT_CHARS, gt=0)


class ExtractionMetadata(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_id: UUID
    content_type: str
    format: Literal["pdf", "text", "markdown", "docx"]
    page_count: int | None = None
    character_count: int
    byte_count: int
    status: Literal["ready", "truncated"]
    truncated: bool
    warnings: list[str] = Field(default_factory=list)
    extractor_version: str = EXTRACTOR_VERSION
    extracted_at: datetime


class ExtractedDocument(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str
    metadata: ExtractionMetadata


class ExtractionError(Exception):
    status_code = 422
    error_code = "EXTRACTION_FAILED"
    message = "The document text could not be extracted."
    retryable = False


class UnsupportedFormatError(ExtractionError):
    error_code = "EXTRACTION_UNSUPPORTED_FORMAT"
    message = "The document format is not supported."


class MalformedDocumentError(ExtractionError):
    error_code = "EXTRACTION_MALFORMED_DOCUMENT"
    message = "The document is malformed."


class EncryptedPDFError(ExtractionError):
    error_code = "EXTRACTION_ENCRYPTED_PDF"
    message = "Encrypted PDF documents are not supported."


class InvalidEncodingError(ExtractionError):
    error_code = "EXTRACTION_INVALID_ENCODING"
    message = "The text document encoding is invalid."


class ExtractionSizeLimitError(ExtractionError):
    error_code = "EXTRACTION_SIZE_LIMIT"
    message = "The document exceeds the extraction size limit."


class ExtractionTimeoutError(ExtractionError):
    status_code = 504
    error_code = "EXTRACTION_TIMEOUT"
    message = "The document extraction timed out."
    retryable = True


class EmptyExtractedTextError(ExtractionError):
    error_code = "EXTRACTION_EMPTY_TEXT"
    message = "The document contains no extractable text."


class ParserUnavailableError(ExtractionError):
    status_code = 503
    error_code = "EXTRACTION_PARSER_UNAVAILABLE"
    message = "The document parser is unavailable."
    retryable = True


class InternalExtractionError(ExtractionError):
    status_code = 500
    error_code = "EXTRACTION_INTERNAL_ERROR"
    message = "The document could not be processed."
    retryable = True


class DocumentExtractor(Protocol):
    format: Literal["pdf", "text", "markdown", "docx"]

    def extract(self, request: ExtractionRequest) -> tuple[str, int | None]: ...


def normalize_extracted_text(text: str) -> str:
    normalized = unicodedata.normalize("NFC", text)
    normalized = normalized.replace("\r\n", "\n").replace("\r", "\n")
    normalized = "".join(char for char in normalized if char in {"\n", "\f", "\t"} or not unicodedata.category(char).startswith("C"))
    normalized = re.sub(r"[ \t]+", " ", normalized)
    normalized = re.sub(r"[ \t]*\n[ \t]*", "\n", normalized)
    normalized = re.sub(r"\n{3,}", "\n\n", normalized)
    normalized = re.sub(r"\n[ \t]*\f[ \t]*\n", "\n\n\f\n\n", normalized)
    return normalized.strip(" \n\f")


def _format_for(request: ExtractionRequest) -> Literal["pdf", "text", "markdown", "docx"]:
    filename = request.original_filename.lower()
    content_type = request.content_type.lower().split(";", 1)[0].strip()
    pairs = {
        ".pdf": ("application/pdf", "pdf"),
        ".txt": ("text/plain", "text"),
        ".md": ("text/markdown", "markdown"),
        ".markdown": ("text/markdown", "markdown"),
        ".docx": (
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            "docx",
        ),
    }
    extension = next((suffix for suffix in pairs if filename.endswith(suffix)), None)
    if extension is None:
        raise UnsupportedFormatError()
    expected_mime, document_format = pairs[extension]
    if document_format == "markdown" and content_type == "text/plain":
        return document_format  # Controlled compatibility for common Markdown uploads.
    if content_type != expected_mime:
        raise UnsupportedFormatError()
    return document_format


def _finalize(request: ExtractionRequest, format_name, text: str, page_count: int | None) -> ExtractedDocument:
    normalized = normalize_extracted_text(text)
    if not normalized:
        raise EmptyExtractedTextError()
    truncated = len(normalized) > request.max_output_chars
    if truncated:
        normalized = normalized[: request.max_output_chars].rstrip()
    return ExtractedDocument(
        text=normalized,
        metadata=ExtractionMetadata(
            document_id=request.document_id,
            content_type=request.content_type,
            format=format_name,
            page_count=page_count,
            character_count=len(normalized),
            byte_count=len(normalized.encode("utf-8")),
            status="truncated" if truncated else "ready",
            truncated=truncated,
            warnings=["EXTRACTED_TEXT_TRUNCATED"] if truncated else [],
            extracted_at=datetime.now().astimezone(),
        ),
    )


class DocumentExtractionService:
    def __init__(self, extractors: dict[str, DocumentExtractor]) -> None:
        self._extractors = extractors

    def extract(self, request: ExtractionRequest) -> ExtractedDocument:
        if len(request.content) > request.max_input_bytes:
            raise ExtractionSizeLimitError()
        format_name = _format_for(request)
        extractor = self._extractors.get(format_name)
        if extractor is None:
            raise ParserUnavailableError()
        try:
            text, page_count = extractor.extract(request)
            return _finalize(request, format_name, text, page_count)
        except ExtractionError:
            raise
        except TimeoutError:
            raise ExtractionTimeoutError() from None
        except Exception:
            raise MalformedDocumentError() from None


class FakeDocumentExtractor:
    format = "text"

    def extract(self, request: ExtractionRequest) -> tuple[str, int | None]:
        return request.content.decode("utf-8"), None
