from __future__ import annotations

from io import BytesIO

from packages.domain.extraction import (
    DocumentExtractor,
    EncryptedPDFError,
    ExtractionRequest,
    InvalidEncodingError,
    MalformedDocumentError,
    ParserUnavailableError,
)


class TextDocumentExtractor(DocumentExtractor):
    format = "text"

    def extract(self, request: ExtractionRequest) -> tuple[str, int | None]:
        try:
            return request.content.decode("utf-8-sig"), None
        except UnicodeDecodeError:
            raise InvalidEncodingError() from None


class MarkdownDocumentExtractor(TextDocumentExtractor):
    format = "markdown"


class PDFDocumentExtractor(DocumentExtractor):
    format = "pdf"

    def extract(self, request: ExtractionRequest) -> tuple[str, int | None]:
        try:
            from pypdf import PdfReader
        except ImportError:
            raise ParserUnavailableError() from None
        try:
            reader = PdfReader(BytesIO(request.content), strict=False)
            if reader.is_encrypted:
                raise EncryptedPDFError()
            pages = []
            for page in reader.pages:
                pages.append(page.extract_text() or "")
            return "\n\n\f\n\n".join(pages), len(reader.pages)
        except EncryptedPDFError:
            raise
        except Exception:
            raise MalformedDocumentError() from None


class DOCXDocumentExtractor(DocumentExtractor):
    format = "docx"

    def extract(self, request: ExtractionRequest) -> tuple[str, int | None]:
        try:
            from docx import Document
            from docx.table import Table
            from docx.text.paragraph import Paragraph
        except ImportError:
            raise ParserUnavailableError() from None
        try:
            document = Document(BytesIO(request.content))
            blocks: list[str] = []
            for child in document.element.body.iterchildren():
                if child.tag.endswith("}p"):
                    blocks.append(Paragraph(child, document).text)
                elif child.tag.endswith("}tbl"):
                    table = Table(child, document)
                    for row in table.rows:
                        blocks.append(" | ".join(cell.text for cell in row.cells))
            return "\n\n".join(blocks), None
        except Exception:
            raise MalformedDocumentError() from None


def create_document_extraction_service():
    from packages.domain.extraction import DocumentExtractionService

    return DocumentExtractionService(
        {
            "pdf": PDFDocumentExtractor(),
            "text": TextDocumentExtractor(),
            "markdown": MarkdownDocumentExtractor(),
            "docx": DOCXDocumentExtractor(),
        }
    )
