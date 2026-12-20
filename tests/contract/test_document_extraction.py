from __future__ import annotations

from io import BytesIO
from uuid import UUID

import pytest

from packages.domain.extraction import (
    DocumentExtractionService,
    EmptyExtractedTextError,
    EncryptedPDFError,
    ExtractionRequest,
    ExtractionSizeLimitError,
    InvalidEncodingError,
    MalformedDocumentError,
    UnsupportedFormatError,
    normalize_extracted_text,
)
from packages.extraction.parsers import (
    DOCXDocumentExtractor,
    MarkdownDocumentExtractor,
    PDFDocumentExtractor,
    TextDocumentExtractor,
)


DOCUMENT_ID = UUID("77777777-7777-4777-8777-777777777777")


def service() -> DocumentExtractionService:
    return DocumentExtractionService(
        {
            "pdf": PDFDocumentExtractor(),
            "text": TextDocumentExtractor(),
            "markdown": MarkdownDocumentExtractor(),
            "docx": DOCXDocumentExtractor(),
        }
    )


def request(filename: str, content_type: str, content: bytes, **kwargs) -> ExtractionRequest:
    return ExtractionRequest(
        document_id=DOCUMENT_ID,
        original_filename=filename,
        content_type=content_type,
        content=content,
        **kwargs,
    )


def pdf_bytes(*, encrypted: bool = False) -> bytes:
    from pypdf import PdfWriter
    from pypdf.generic import DictionaryObject, NameObject, NumberObject, StreamObject

    writer = PdfWriter()
    page = writer.add_blank_page(width=612, height=792)
    font = DictionaryObject({NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"), NameObject("/BaseFont"): NameObject("/Helvetica")})
    page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})})
    stream = StreamObject()
    stream._data = b"BT /F1 12 Tf 72 720 Td (Hello PDF) Tj ET"
    stream[NameObject("/Length")] = NumberObject(len(stream._data))
    page[NameObject("/Contents")] = stream
    if encrypted:
        writer.encrypt("secret")
    output = BytesIO()
    writer.write(output)
    return output.getvalue()


def docx_bytes() -> bytes:
    from docx import Document

    document = Document()
    document.add_paragraph("Hello DOCX")
    table = document.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "A"
    table.cell(0, 1).text = "B"
    table.cell(1, 0).text = "C"
    table.cell(1, 1).text = "D"
    output = BytesIO()
    document.save(output)
    return output.getvalue()


def test_normalization_is_deterministic_and_preserves_page_boundaries() -> None:
    assert normalize_extracted_text(" A\r\n\r\n\r\nB \f C ") == "A\n\nB \f C"


def test_plain_text_and_markdown_extraction() -> None:
    text = service().extract(request("notes.txt", "text/plain", b"Hello\r\n\r\nworld"))
    markdown = service().extract(request("notes.md", "text/markdown", b"# Title\r\n\r\nBody"))

    assert text.text == "Hello\n\nworld"
    assert text.metadata.format == "text"
    assert markdown.text == "# Title\n\nBody"
    assert markdown.metadata.format == "markdown"
    assert text.metadata.character_count == len(text.text)


def test_pdf_and_docx_extraction_with_safe_metadata() -> None:
    pdf = service().extract(request("file.pdf", "application/pdf", pdf_bytes()))
    docx = service().extract(
        request(
            "file.docx",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            docx_bytes(),
        )
    )

    assert "Hello PDF" in pdf.text
    assert pdf.metadata.page_count == 1
    assert "Hello DOCX" in docx.text
    assert "A | B" in docx.text
    assert "Hello PDF" not in pdf.metadata.model_dump_json()


def test_extraction_rejects_unsupported_malformed_encrypted_and_invalid_encoding() -> None:
    with pytest.raises(UnsupportedFormatError):
        service().extract(request("file.exe", "application/octet-stream", b"x"))
    with pytest.raises(MalformedDocumentError):
        service().extract(request("file.pdf", "application/pdf", b"not a pdf"))
    with pytest.raises(EncryptedPDFError):
        service().extract(request("file.pdf", "application/pdf", pdf_bytes(encrypted=True)))
    with pytest.raises(InvalidEncodingError):
        service().extract(request("file.txt", "text/plain", b"\xff\xfe"))
    with pytest.raises(EmptyExtractedTextError):
        service().extract(request("file.txt", "text/plain", b" \r\n "))


def test_extraction_enforces_input_and_output_limits_without_raw_errors() -> None:
    with pytest.raises(ExtractionSizeLimitError):
        service().extract(request("file.txt", "text/plain", b"12345", max_input_bytes=4))

    result = service().extract(
        request("file.txt", "text/plain", b"abcdefgh", max_output_chars=4)
    )
    assert result.text == "abcd"
    assert result.metadata.truncated is True
    assert result.metadata.status == "truncated"
    assert result.metadata.warnings == ["EXTRACTED_TEXT_TRUNCATED"]
    assert "abcdefgh" not in str(result.metadata)
